"""Évaluation automatique des runs de regroupement (TD 6).

Après chaque run : métriques -> seuils (config/evaluation.yaml) -> règle de dérive (en
comparant aux jours précédents) -> verdict enregistré sur le run :

* ``recale``  : un garde-fou est franchi ; le run est tracé mais ne touche pas aux thèmes ;
* ``revue``   : les seuils passent, mais une alerte de dérive revient N jours de suite ;
  les thèmes sont publiés et un humain doit regarder ;
* ``accepte`` : tout va bien.

Le cœur (``verifier_seuils``, ``alertes_derive``, ``decider``) est pur et testé en CI.

    python -m gazette.evaluation ci                 # CI : évalue config/clustering.yaml sur le jeu de la veille
    python -m gazette.evaluation exporter-jeu       # régénère evaluation/jeu-reference.npz depuis la base
    python -m gazette.evaluation echantillon        # tire 10 articles du run en service à relire
    python -m gazette.evaluation relecture FICHIER --par NOM   # enregistre la relecture
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import statistics
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

CHEMIN_CONFIG_DEFAUT = Path("config/evaluation.yaml")
PARIS = ZoneInfo("Europe/Paris")


def charger_config_evaluation(chemin: Path | str | None = None) -> dict[str, Any]:
    cible = Path(chemin or os.getenv("EVALUATION_CONFIG") or CHEMIN_CONFIG_DEFAUT)
    with cible.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# --- le cœur, sans base -------------------------------------------------------------------


def verifier_seuils(m: dict[str, Any], seuils: dict[str, Any]) -> list[dict[str, Any]]:
    """Garde-fous bloquants. Une métrique absente (None) échoue son seuil."""

    def ligne(nom: str, valeur: Any, seuil: float, sens: str) -> dict[str, Any]:
        if valeur is None:
            ok = False
        else:
            ok = valeur >= seuil if sens == "min" else valeur <= seuil
        return {"nom": nom, "valeur": valeur, "seuil": seuil, "sens": sens, "ok": ok}

    # Une règle ne s'applique que si son seuil est dans la config : les actualités (v3) n'ont
    # pas de seuil de bruit (les articles peu repris sont hors des actualités, c'est voulu).
    regles = [
        ("nb_articles", "nb_articles", "nb_articles_min", "min"),
        ("nb_themes_min", "nb_themes", "nb_themes_min", "min"),
        ("nb_themes_max", "nb_themes", "nb_themes_max", "max"),
        ("part_bruit", "part_bruit", "part_bruit_max", "max"),
        ("plus_gros_theme", "plus_gros_theme", "plus_gros_theme_max", "max"),
        ("silhouette", "silhouette", "silhouette_min", "min"),
        ("cohesion_min", "cohesion_min", "cohesion_min", "min"),
        ("confiance_moyenne", "confiance_moyenne", "confiance_moyenne_min", "min"),
    ]
    # métriques qu'une version plus ancienne ne calcule pas : pas de seuil si absentes
    facultatives = {"confiance_moyenne"}
    lignes = [ligne(nom, m.get(met), seuils[cle], sens)
              for nom, met, cle, sens in regles
              if cle in seuils and (met not in facultatives or m.get(met) is not None)]
    # Grands thèmes (version 2+) : seuils appliqués seulement aux runs qui en ont, pour qu'un
    # retour arrière vers une version 1.x reste évaluable.
    if m.get("nb_grands_themes") is not None:
        lignes += [
            ligne("nb_grands_themes_min", m["nb_grands_themes"],
                  seuils["nb_grands_themes_min"], "min"),
            ligne("nb_grands_themes_max", m["nb_grands_themes"],
                  seuils["nb_grands_themes_max"], "max"),
            ligne("plus_gros_grand_theme", m.get("plus_gros_grand_theme"),
                  seuils["plus_gros_grand_theme_max"], "max"),
            ligne("part_divers", m.get("part_divers"), seuils["part_divers_max"], "max"),
        ]
    return lignes


def alertes_derive(
    m: dict[str, Any], surveillance: dict[str, Any], mediane_nb_themes: float | None
) -> list[str]:
    """Alertes de dérive (non bloquantes seules) pour un run."""
    alertes = []
    for met, cle, sens in (
        ("part_bruit", "part_bruit_max", "max"),
        ("silhouette", "silhouette_min", "min"),
        ("plus_gros_theme", "plus_gros_theme_max", "max"),
        ("part_divers", "part_divers_max", "max"),
        ("plus_gros_grand_theme", "plus_gros_grand_theme_max", "max"),
        ("cohesion_min", "cohesion_min", "min"),
        ("confiance_moyenne", "confiance_moyenne_min", "min"),
    ):
        v = m.get(met)
        if v is None or cle not in surveillance:
            continue
        if (sens == "max" and v > surveillance[cle]) or (sens == "min" and v < surveillance[cle]):
            alertes.append(met)
    if mediane_nb_themes and m.get("nb_themes") is not None:
        ecart = abs(m["nb_themes"] - mediane_nb_themes) / mediane_nb_themes
        if ecart > surveillance["variation_nb_themes_max"]:
            alertes.append("variation_nb_themes")
    return alertes


def alertes_persistantes(
    alertes: list[str], alertes_jours_precedents: list[list[str]], jours_consecutifs: int
) -> list[str]:
    """Alertes présentes aujourd'hui ET sur chacun des (N-1) jours précédents.

    `alertes_jours_precedents` : un élément par jour, le plus récent d'abord (la veille).
    Un jour sans run évalué interrompt la série.
    """
    precedents = alertes_jours_precedents[: max(jours_consecutifs - 1, 0)]
    if len(precedents) < jours_consecutifs - 1:
        return []
    return [a for a in alertes if all(a in jour for jour in precedents)]


def decider(echecs: list[dict], persistantes: list[str]) -> str:
    if echecs:
        return "recale"
    if persistantes:
        return "revue"
    return "accepte"


def evaluer_metriques(
    m: dict[str, Any],
    cfg: dict[str, Any],
    mediane_nb_themes: float | None = None,
    alertes_jours_precedents: list[list[str]] | None = None,
) -> dict[str, Any]:
    """Métriques -> seuils -> dérive -> verdict. Renvoie tout ce qui est enregistré sur le run.

    Un run `actualites` (v3) est jugé avec `seuils_actualites` et `surveillance_actualites` ;
    les autres (bertopic, v1.x/v2.x) avec `seuils` et `surveillance`.
    """
    actu = m.get("algorithme") == "actualites"
    seuils = verifier_seuils(m, cfg["seuils_actualites" if actu else "seuils"])
    echecs = [s for s in seuils if not s["ok"]]
    derive_cfg = cfg["derive"]
    surveillance = derive_cfg["surveillance_actualites" if actu else "surveillance"]
    alertes = alertes_derive(m, surveillance, mediane_nb_themes)
    persistantes = alertes_persistantes(
        alertes, alertes_jours_precedents or [], int(derive_cfg["jours_consecutifs"])
    )
    return {
        "verdict": decider(echecs, persistantes),
        "metriques": {k: m.get(k) for k in (
            "nb_articles", "nb_themes", "taille_mediane", "part_bruit", "silhouette",
            "plus_gros_theme", "nb_grands_themes", "plus_gros_grand_theme", "part_divers",
            "cohesion_min", "confiance_moyenne", "algorithme")},
        "seuils": seuils,
        "echecs": [s["nom"] for s in echecs],
        "derive": {
            "alertes": alertes,
            "persistantes": persistantes,
            "mediane_nb_themes": mediane_nb_themes,
            "jours_precedents": alertes_jours_precedents or [],
        },
    }


# --- avec la base -------------------------------------------------------------------------


def historique_jours(
    conn, avant: datetime, jours: int, algorithme: str | None = None
) -> list[dict[str, Any]]:
    """Dernier run évalué de chacun des `jours` jours précédents (UTC), le plus récent d'abord.

    Seulement les runs du même algorithme : 80 sujets BERTopic contre 20 actualités ne se
    comparent pas (sinon le premier jour de la v3 déclencherait une fausse dérive).
    """
    debut = (avant - timedelta(days=jours)).date()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT ON (execute_le::date)
                   execute_le::date, run_id, nb_themes, verdict, evaluation
            FROM runs_clustering
            WHERE verdict IS NOT NULL AND execute_le::date >= %s AND execute_le::date < %s
              AND (%s::text IS NULL OR algorithme = %s)
            ORDER BY execute_le::date DESC, execute_le DESC
            """,
            (debut, avant.date(), algorithme, algorithme),
        )
        lignes = cur.fetchall()
    return [
        {"jour": j, "run_id": r, "nb_themes": n, "verdict": v, "evaluation": e or {}}
        for j, r, n, v, e in lignes
    ]


def contexte_derive(historique: list[dict[str, Any]], avant: date) -> tuple[float | None, list]:
    """Médiane du nombre de thèmes (runs non recalés) et alertes par jour consécutif."""
    valides = [h["nb_themes"] for h in historique if h["verdict"] != "recale"]
    mediane = float(statistics.median(valides)) if valides else None
    par_jour = {h["jour"]: h["evaluation"].get("derive", {}).get("alertes", []) for h in historique}
    consecutifs = []
    jour = avant - timedelta(days=1)
    while jour in par_jour:
        consecutifs.append(par_jour[jour])
        jour -= timedelta(days=1)
    return mediane, consecutifs


def metriques_grands_themes(themes: list[dict[str, Any]], nom_divers: str = "Divers") -> dict:
    """nb_grands_themes, plus_gros_grand_theme, part_divers ; vide si le run n'en a pas (v1.x)."""
    par_gt: dict[str, int] = {}
    for t in themes:
        if t.get("grand_theme"):
            par_gt[t["grand_theme"]] = par_gt.get(t["grand_theme"], 0) + t["taille"]
    if not par_gt:
        return {}
    total = sum(par_gt.values())
    return {
        "nb_grands_themes": len(par_gt),
        "plus_gros_grand_theme": round(max(par_gt.values()) / total, 4),
        "part_divers": round(par_gt.get(nom_divers, 0) / total, 4),
    }


def evaluer_run(conn, run_id: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Évalue un run tracé et enregistre le verdict sur sa ligne de runs_clustering."""
    cfg = cfg or charger_config_evaluation()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT execute_le, nb_articles, nb_themes, taille_mediane, part_bruit, silhouette,
                   artefacts, algorithme
            FROM runs_clustering WHERE run_id = %s
            """,
            (run_id,),
        )
        ligne = cur.fetchone()
    if ligne is None:
        raise ValueError(f"run inconnu : {run_id}")
    (execute_le, nb_articles, nb_themes, taille_mediane, part_bruit, silhouette, artefacts,
     algorithme) = ligne
    themes = (artefacts or {}).get("themes", [])
    tailles = [t["taille"] for t in themes]
    cohesions = [t["cohesion"] for t in themes if t.get("cohesion") is not None]
    scores = [t["score_confiance"] for t in themes if t.get("score_confiance") is not None]
    m = {
        "algorithme": algorithme,
        "cohesion_min": min(cohesions) if cohesions else None,
        "confiance_moyenne": round(sum(scores) / len(scores), 4) if scores else None,
        "nb_articles": nb_articles,
        "nb_themes": nb_themes,
        "taille_mediane": taille_mediane,
        "part_bruit": part_bruit,
        "silhouette": silhouette,
        "plus_gros_theme": round(max(tailles) / nb_articles, 4) if tailles and nb_articles else None,
        **metriques_grands_themes((artefacts or {}).get("themes", [])),
    }
    historique = historique_jours(
        conn, execute_le, int(cfg["derive"]["historique_jours"]), algorithme
    )
    mediane, consecutifs = contexte_derive(historique, execute_le.date())
    resultat = evaluer_metriques(m, cfg, mediane, consecutifs)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            UPDATE runs_clustering
            SET verdict = %s, evaluation = %s, evalue_le = now()
            WHERE run_id = %s
            """,
            (resultat["verdict"], json.dumps(resultat, default=str), run_id),
        )
    return {"run_id": run_id, **resultat}


def resume_texte(resultat: dict[str, Any]) -> str:
    """Quelques lignes lisibles (mail d'alerte, résumé de CI)."""
    lignes = [f"verdict : {resultat['verdict'].upper()}"]
    for s in resultat["seuils"]:
        signe = ">=" if s["sens"] == "min" else "<="
        lignes.append(
            f"  {'OK ' if s['ok'] else 'KO '} {s['nom']:<16} {s['valeur']!s:<8} (attendu {signe} {s['seuil']})"
        )
    d = resultat["derive"]
    if d["alertes"]:
        lignes.append(f"  dérive : {', '.join(d['alertes'])} ; persistantes : {d['persistantes'] or 'aucune'}")
    return "\n".join(lignes)


# --- CI : évaluer une PR sur le jeu de la veille --------------------------------------------


def _git_show(base: str, chemin: str) -> str:
    return subprocess.run(
        ["git", "show", f"{base}:{chemin}"],
        capture_output=True, text=True, check=True, encoding="utf-8",
    ).stdout


def lire_version_base(base: str) -> dict[str, Any] | None:
    """Config effective (fichiers référencés compris) sur la branche cible de la PR.

    Comparer les configs effectives fait qu'une modification de config/grands_themes.yaml ou
    de la liste de mots vides compte comme un changement de paramètres. None si absente.
    """
    from gazette.clustering import completer_config

    try:
        cfg = yaml.safe_load(_git_show(base, "config/clustering.yaml"))
        return completer_config(cfg, lambda nom: _git_show(base, f"config/{nom}"))
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def verifier_version(cfg: dict[str, Any], cfg_base: dict[str, Any] | None) -> str | None:
    """Erreur si les paramètres changent sans que `version` change. None si tout va bien."""
    if cfg_base is None:
        return None
    sans_version = {k: v for k, v in cfg.items() if k != "version"}
    base_sans_version = {k: v for k, v in cfg_base.items() if k != "version"}
    if sans_version != base_sans_version and cfg.get("version") == cfg_base.get("version"):
        return (f"les paramètres de config/clustering.yaml changent mais `version` reste "
                f"{cfg.get('version')} : incrémentez-la")
    return None


def charger_jeu(chemin: Path) -> tuple[list[str], Any, dict[str, Any], list[str | None], Any]:
    """Identifiants, vecteurs, métadonnées, source et noms propres de chaque article.

    Source : None si le jeu est antérieur à la v3 (les actualités, qui comptent les sources,
    n'y trouveront rien). Noms propres : None si le jeu est antérieur à la 3.1.0.
    """
    import numpy as np

    with np.load(chemin, allow_pickle=False) as npz:
        ids = [str(i) for i in npz["ids"]]
        vecteurs = npz["vecteurs"].astype(np.float32)
        meta = json.loads(str(npz["meta"]))
        sources = [str(x) for x in npz["sources"]] if "sources" in npz else [None] * len(ids)
        ents = [json.loads(str(x)) for x in npz["entites"]] if "entites" in npz else None
    return ids, vecteurs, meta, sources, ents


def commande_ci(base: str | None, jeu: str | None) -> int:
    from gazette.clustering import charger_config, regrouper

    cfg_eval = charger_config_evaluation()
    cfg = charger_config()
    sortie = ["## Évaluation du modèle sur le jeu de la veille", ""]
    code = 0

    erreur_version = verifier_version(cfg, lire_version_base(base) if base else None)
    if erreur_version:
        sortie.append(f"❌ {erreur_version}")
        code = 1

    chemin = Path(jeu or cfg_eval["ci"]["jeu_reference"])
    ids, vecteurs, meta, sources, ents = charger_jeu(chemin)
    age = (datetime.now(timezone.utc).date() - date.fromisoformat(meta["jour"])).days
    sortie += [
        f"* version proposée : `{cfg.get('version')}`",
        (f"* jeu : `{chemin}` — journée du {meta['jour']}, {len(ids)} articles, "
        f"hash `{meta['hash_entree']}`, modèle `{meta['modele']}` (âge : {age} j)"),
    ]
    if meta["modele"] != cfg["embeddings"]["modele"]:
        sortie.append("❌ le modèle d'embedding change : régénérez le jeu avec "
                      "`python -m gazette.evaluation exporter-jeu` (nouveau modèle) dans la PR")
        code = 1
    elif age > int(cfg_eval["ci"]["age_max_jours"]):
        sortie.append(f"⚠️ jeu vieux de {age} jours : régénérez-le avec "
                      "`python -m gazette.evaluation exporter-jeu`")

    if code == 0 or meta["modele"] == cfg["embeddings"]["modele"]:
        articles = [{"id": i, "source": s} for i, s in zip(ids, sources, strict=True)]
        if ents is not None:
            for a, e in zip(articles, ents, strict=True):
                a["entites"] = e
        res = regrouper(articles, vecteurs, ids, cfg)
        m = {"nb_articles": len(ids), "algorithme": cfg.get("algorithme"), **res["metriques"]}
        # pas d'historique en CI : seuls les garde-fous comptent
        resultat = evaluer_metriques(m, cfg_eval)
        sortie += ["", "```", resume_texte(resultat), "```"]
        par_gt: dict[str, list] = {}
        for t in res["themes"]:
            if t.get("grand_theme"):
                par_gt.setdefault(t["grand_theme"], []).append(t["taille"])
        if cfg.get("algorithme") == "actualites" and res["themes"]:
            sortie += ["", "| Rang | Sources | Articles | Cohésion | Confiance | Article central |",
                       "|---:|---:|---:|---:|---|---|"]
            for t in res["themes"]:
                conf = (f"{t['confiance']} ({t['score_confiance']:.2f})"
                        if t.get("score_confiance") is not None else "—")
                sortie.append(f"| {t['topic_num']} | {t['nb_sources']} | {t['taille']} | "
                              f"{t['cohesion']:.2f} | {conf} | `{t['article_central']}` |")
            sortie.append("")
        if par_gt:
            sortie += ["", "| Grand thème | Sujets | Articles |", "|---|---:|---:|"]
            for nom, tailles in sorted(par_gt.items(), key=lambda x: -sum(x[1])):
                sortie.append(f"| {nom} | {len(tailles)} | {sum(tailles)} |")
            sortie.append("")
        if resultat["verdict"] == "recale":
            sortie.append("❌ recalé : cette version ne passera pas en production")
            code = 1
        else:
            sortie.append("✅ passe les seuils : le merge l'enregistrera comme candidate, "
                          "le pipeline la promouvra à son prochain run si elle passe aussi sur les données du jour")

    texte = "\n".join(sortie)
    print(texte)
    resume = os.getenv("GITHUB_STEP_SUMMARY")
    if resume:
        with open(resume, "a", encoding="utf-8") as f:
            f.write(texte + "\n")
    return code


def commande_exporter_jeu(sortie: str | None, jour: str | None) -> int:
    """Articles propres d'une journée (la veille, heure de Paris) et leurs vecteurs.

    Les vecteurs viennent du cache `embeddings` ; ceux qui manquent sont calculés (et mis en
    cache). Le jeu contient les identifiants, les vecteurs, la source et les noms propres
    (mots à majuscule, en minuscules) de chaque article ; aucun titre ni extrait.
    """
    import numpy as np

    from gazette.clustering import calculer_hash_entree, charger_config
    from gazette.db import connexion
    from gazette.embeddings import obtenir_embeddings

    cfg = charger_config()
    modele = cfg["embeddings"]["modele"]
    j = date.fromisoformat(jour) if jour else datetime.now(PARIS).date() - timedelta(days=1)
    debut = datetime.combine(j, datetime.min.time(), PARIS)
    fin = debut + timedelta(days=1)
    with connexion() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, titre, extrait, source FROM articles_propres
                WHERE publie_le >= %s AND publie_le < %s ORDER BY id
                """,
                (debut, fin),
            )
            articles = [{"id": i, "titre": t, "extrait": e, "source": src}
                        for i, t, e, src in cur.fetchall()]
        vecteurs_par_id, _stats = obtenir_embeddings(
            conn, articles, modele, batch_size=int(cfg["embeddings"].get("batch_size", 32))
        )
    from gazette.clustering import entites

    stop = set(cfg["vectorizer"].get("stop_words") or [])
    lignes = [(a["id"], a["titre"], vecteurs_par_id[a["id"]], a["source"],
               sorted(entites(f"{a['titre']} {a['extrait']}", stop))) for a in articles]
    if not lignes:
        print(f"aucun article vectorisé avec {modele} le {j}", file=sys.stderr)
        return 1
    ids = np.array([lg[0] for lg in lignes])
    vecteurs = np.array([lg[2] for lg in lignes], dtype=np.float32)
    meta = {
        "jour": j.isoformat(),
        "modele": modele,
        "nb_articles": len(lignes),
        "hash_entree": calculer_hash_entree([{"id": lg[0], "titre": lg[1]} for lg in lignes]),
        "exporte_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    cible = Path(sortie or charger_config_evaluation()["ci"]["jeu_reference"])
    cible.parent.mkdir(parents=True, exist_ok=True)
    sources = np.array([lg[3] for lg in lignes])
    noms_propres = np.array([json.dumps(lg[4], ensure_ascii=False) for lg in lignes])
    np.savez_compressed(cible, ids=ids, vecteurs=vecteurs, sources=sources,
                        entites=noms_propres, meta=np.array(json.dumps(meta)))
    print(f"{cible} : {len(lignes)} articles du {j} ({modele}), hash {meta['hash_entree']}")
    return 0


# --- relecture humaine d'un échantillon ----------------------------------------------------

COLONNES_RELECTURE = ["run_id", "article_id", "source", "titre", "theme", "bien_place", "commentaire"]


def commande_echantillon(sortie: str | None, graine: int | None) -> int:
    """Tire N articles au hasard parmi les thèmes du run en service, à relire à la main."""
    from gazette.db import connexion

    n = int(charger_config_evaluation()["relecture"]["taille_echantillon"])
    with connexion() as conn, conn.cursor() as cur:
        cur.execute("SELECT run_id FROM themes ORDER BY id DESC LIMIT 1")
        ligne = cur.fetchone()
        if ligne is None:
            print("aucun thème publié", file=sys.stderr)
            return 1
        run_id = ligne[0]
        cur.execute(
            """
            SELECT at.article_id, a.source, a.titre, t.nom
            FROM articles_themes at
            JOIN themes t ON t.id = at.theme_id
            JOIN articles_propres a ON a.id = at.article_id
            WHERE at.run_id = %s ORDER BY at.article_id
            """,
            (run_id,),
        )
        lignes = cur.fetchall()
    tirage = random.Random(graine).sample(lignes, min(n, len(lignes)))
    cible = Path(sortie or f"data/relectures/{run_id}.csv")
    cible.parent.mkdir(parents=True, exist_ok=True)
    with cible.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLONNES_RELECTURE)
        for article_id, source, titre, theme in tirage:
            w.writerow([run_id, article_id, source, titre, theme, "", ""])
    print(f"{cible} : {len(tirage)} articles du run {run_id} à relire "
          "(colonne bien_place : oui / non)")
    return 0


def lire_relecture(chemin: Path) -> list[dict[str, Any]]:
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    resultat = []
    for lg in lignes:
        valeur = (lg.get("bien_place") or "").strip().lower()
        if valeur not in ("oui", "non"):
            raise ValueError(f"bien_place doit valoir oui ou non (article {lg['article_id']})")
        resultat.append({**lg, "bien_place": valeur == "oui"})
    return resultat


def commande_relecture(fichier: str, par: str) -> int:
    from gazette.db import connexion

    lignes = lire_relecture(Path(fichier))
    seuil = float(charger_config_evaluation()["relecture"]["bien_places_min"])
    with connexion() as conn, conn.transaction(), conn.cursor() as cur:
        for lg in lignes:
            cur.execute(
                """
                INSERT INTO relectures (run_id, article_id, theme, bien_place, relu_par, commentaire)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id, article_id) DO UPDATE
                SET bien_place = EXCLUDED.bien_place, relu_par = EXCLUDED.relu_par,
                    relu_le = now(), commentaire = EXCLUDED.commentaire
                """,
                (lg["run_id"], lg["article_id"], lg["theme"], lg["bien_place"], par,
                 lg.get("commentaire") or None),
            )
    taux = sum(lg["bien_place"] for lg in lignes) / len(lignes)
    verdict = "OK" if taux >= seuil else "REVUE demandée"
    print(f"{len(lignes)} relectures enregistrées : {taux:.0%} bien placés (seuil {seuil:.0%}) -> {verdict}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m gazette.evaluation")
    sous = parser.add_subparsers(dest="commande", required=True)
    p = sous.add_parser("ci", help="évalue config/clustering.yaml sur le jeu de référence")
    p.add_argument("--base", help="branche cible de la PR, ex. origin/dev")
    p.add_argument("--jeu")
    p = sous.add_parser("exporter-jeu", help="exporte le jeu de la veille (vecteurs) depuis la base")
    p.add_argument("--sortie")
    p.add_argument("--jour", help="AAAA-MM-JJ (défaut : la veille)")
    p = sous.add_parser("echantillon", help="tire les articles à relire")
    p.add_argument("--sortie")
    p.add_argument("--graine", type=int)
    p = sous.add_parser("relecture", help="enregistre une relecture")
    p.add_argument("fichier")
    p.add_argument("--par", required=True)
    args = parser.parse_args(argv)
    if args.commande == "ci":
        return commande_ci(args.base, args.jeu)
    if args.commande == "exporter-jeu":
        return commande_exporter_jeu(args.sortie, args.jour)
    if args.commande == "echantillon":
        return commande_echantillon(args.sortie, args.graine)
    return commande_relecture(args.fichier, args.par)


if __name__ == "__main__":
    sys.exit(main())
