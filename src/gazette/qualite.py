"""Passage de qualité : brut -> normalisation -> règles -> articles_propres / rejets -> rapport.

    python -m gazette.qualite        (un passage à la main, hors Airflow)

Idempotent : un article du brut déjà traité (présent dans articles_propres ou rejets) n'est
pas retraité. Le rapport du jour (rapports/qualite-AAAA-MM-JJ.md) cumule les passages du jour
et est réécrit à chaque passage.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from gazette.normalisation import normaliser_article
from gazette.regles import IDS, MIN_ENTREES_SOURCE, SEUIL_POIDS_SOURCE, regles_lourdes, trier

RETENTION_PROPRES = timedelta(days=90)
RETENTION_REJETS = timedelta(days=30)
FENETRE_DOUBLONS = timedelta(hours=48)


def dossier_rapports() -> Path:
    return Path(os.getenv("RAPPORTS_DIR", "data/rapports"))


# ---- Lecture du brut ----
def lire_brut(racine: Path) -> list[dict]:
    """Toutes les lignes du brut, avec `fichier_brut` (chemin relatif) pour la traçabilité."""
    items = []
    for fichier in sorted(racine.glob("dt=*/*.jsonl")):
        relatif = fichier.relative_to(racine).as_posix()
        with fichier.open(encoding="utf-8") as f:
            items.extend({**json.loads(ligne), "fichier_brut": relatif} for ligne in f if ligne.strip())
    return items


# ---- Base ----
def ids_deja_traites(conn, ids: list[str]) -> set[str]:
    lignes = conn.execute(
        "SELECT id FROM articles_propres WHERE id = ANY(%s)"
        " UNION SELECT id FROM rejets WHERE id = ANY(%s)",
        (ids, ids),
    ).fetchall()
    return {ligne[0] for ligne in lignes}


def cles_recentes(conn, maintenant: datetime) -> dict[str, str]:
    """{cle_titre: source} des articles propres récents : une reprise tardive reste un doublon."""
    lignes = conn.execute(
        "SELECT cle_titre, source FROM articles_propres WHERE publie_le >= %s",
        (maintenant - FENETRE_DOUBLONS,),
    ).fetchall()
    return {cle: source for cle, source in lignes}


def extraits_recents(conn, maintenant: datetime) -> dict[str, str]:
    """{cle_titre: extrait} des articles propres récents : R10 compare aussi l'extrait."""
    lignes = conn.execute(
        "SELECT cle_titre, extrait FROM articles_propres WHERE publie_le >= %s",
        (maintenant - FENETRE_DOUBLONS,),
    ).fetchall()
    return {cle: extrait for cle, extrait in lignes}


def enregistrer(conn, passage_id: int, gardes: list[dict], rejetes: list[dict]) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO articles_propres (id, source, lien, titre, extrait, rubrique, publie_le,"
            " recupere_le, cle_titre, fichier_brut, passage_id)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
            [
                (a["id"], a["source"], a["lien"], a["titre"], a["resume"], a["rubrique"],
                 a["publie_le"], a["recupere_le"], a["cle_titre"], a["fichier_brut"], passage_id)
                for a in gardes
            ],
        )
        cur.executemany(
            "INSERT INTO rejets (id, source, lien, titre, publie_le, regle, detail, fichier_brut,"
            " passage_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
            [
                (a["id"], a["source"], a.get("lien"), a["titre"], a.get("publie_le"),
                 a["regle"], a["detail"], a["fichier_brut"], passage_id)
                for a in rejetes
            ],
        )


def compter_reprises(conn, rejetes: list[dict], maintenant: datetime) -> int:
    """Ajoute à `nb_reprises` de l'article gardé chaque doublon (R09, R10) qui en est la reprise.

    Même fenêtre de 48 h que `cles_recentes` : on ne compte que sur un article qui pouvait
    être reconnu comme original. Renvoie le nombre de reprises comptées.
    """
    reprises = Counter(a["original"] for a in rejetes if a.get("original"))
    if reprises:
        limite = maintenant - FENETRE_DOUBLONS
        with conn.cursor() as cur:
            cur.executemany(
                "UPDATE articles_propres SET nb_reprises = nb_reprises + %s"
                " WHERE cle_titre = %s AND publie_le >= %s",
                [(n, cle, limite) for cle, n in reprises.items()],
            )
    return sum(reprises.values())


def purger_retention(conn, maintenant: datetime) -> dict:
    """Rétention écrite dans docs/donnees.md : 90 jours de propres, 30 jours de rejets."""
    propres = conn.execute(
        "DELETE FROM articles_propres WHERE publie_le < %s", (maintenant - RETENTION_PROPRES,)
    ).rowcount
    rejets = conn.execute(
        "DELETE FROM rejets WHERE rejete_le < %s", (maintenant - RETENTION_REJETS,)
    ).rowcount
    return {"articles_propres": propres, "rejets": rejets}


def stats_jour(conn, jour: date) -> dict:
    """Chiffres cumulés des passages du jour (UTC) : par règle, par source, top 5."""
    debut = datetime(jour.year, jour.month, jour.day, tzinfo=timezone.utc)
    fin = debut + timedelta(days=1)
    passages = "SELECT id FROM passages_qualite WHERE debut >= %s AND debut < %s"
    nb_passages, entres, gardes, rejetes = conn.execute(
        "SELECT count(*), coalesce(sum(entres), 0), coalesce(sum(gardes), 0),"
        " coalesce(sum(rejetes), 0) FROM passages_qualite WHERE debut >= %s AND debut < %s",
        (debut, fin),
    ).fetchone()
    par_regle = dict(conn.execute(
        f"SELECT regle, count(*) FROM rejets WHERE passage_id IN ({passages})"
        " GROUP BY regle ORDER BY count(*) DESC",
        (debut, fin),
    ).fetchall())
    par_source: dict[str, dict] = {}
    for source, g in conn.execute(
        f"SELECT source, count(*) FROM articles_propres WHERE passage_id IN ({passages})"
        " GROUP BY source",
        (debut, fin),
    ).fetchall():
        par_source.setdefault(source, {"gardes": 0, "rejetes": 0, "regles": {}})["gardes"] = g
    for source, regle, n in conn.execute(
        f"SELECT source, regle, count(*) FROM rejets WHERE passage_id IN ({passages})"
        " GROUP BY source, regle",
        (debut, fin),
    ).fetchall():
        s = par_source.setdefault(source, {"gardes": 0, "rejetes": 0, "regles": {}})
        s["rejetes"] += n
        s["regles"][regle] = n
    lourdes = regles_lourdes(par_source)
    for lourde in lourdes[:12]:  # les exemples à lire avant de toucher à la règle
        lourde["exemples"] = [t for (t,) in conn.execute(
            f"SELECT titre FROM rejets WHERE passage_id IN ({passages}) AND regle = %s"
            " AND source = %s ORDER BY titre LIMIT 3",
            (debut, fin, lourde["regle"], lourde["source"]),
        ).fetchall()]
    top5 = [
        {"regle": r, "source": s, "nombre": n, "exemple": t, "detail": d}
        for r, s, n, t, d in conn.execute(
            f"SELECT regle, source, count(*), min(titre), min(detail) FROM rejets"
            f" WHERE passage_id IN ({passages}) GROUP BY regle, source"
            " ORDER BY count(*) DESC, regle, source LIMIT 5",
            (debut, fin),
        ).fetchall()
    ]
    repris = [
        {"source": s, "titre": t, "nb_reprises": n}
        for s, t, n in conn.execute(
            "SELECT source, titre, nb_reprises FROM articles_propres"
            " WHERE nb_reprises > 0 AND nettoye_le >= %s AND nettoye_le < %s"
            " ORDER BY nb_reprises DESC, titre LIMIT 5",
            (debut, fin),
        ).fetchall()
    ]
    return {
        "jour": jour.isoformat(), "passages": nb_passages, "entres": entres,
        "gardes": gardes, "rejetes": rejetes, "par_regle": par_regle,
        "par_source": par_source, "top5": top5, "repris": repris, "lourdes": lourdes,
    }


# ---- Rapport (pur) ----
def _pct(n: int, total: int) -> str:
    return f"{100 * n / total:.0f} %" if total else "-"


def rendre_rapport(stats: dict, controles: list[dict] | None = None) -> str:
    """Rapport markdown lisible : doit permettre de repérer une règle trop gourmande."""
    e, g, r = stats["entres"], stats["gardes"], stats["rejetes"]
    lignes = [
        f"# Rapport de qualité du {stats['jour']}",
        "",
        f"{stats['passages']} passage(s) aujourd'hui (UTC). Règles : `docs/qualite.md`.",
        "",
        "| Entrés | Gardés | Rejetés | Taux de rejet |",
        "|---:|---:|---:|---:|",
        f"| {e} | {g} | {r} | {_pct(r, e)} |",
        "",
        "## Rejets par règle",
        "",
        "| Règle | Rejets | Part des rejets |",
        "|---|---:|---:|",
    ]
    for regle in IDS:
        n = stats["par_regle"].get(regle, 0)
        lignes.append(f"| `{regle}` | {n} | {_pct(n, r)} |")
    lignes += [
        "",
        "## Par source",
        "",
        "| Source | Entrés | Gardés | Rejetés | Taux de rejet | Règles |",
        "|---|---:|---:|---:|---:|---|",
    ]
    tri = sorted(
        stats["par_source"].items(),
        key=lambda kv: (-kv[1]["rejetes"] / max(1, kv[1]["gardes"] + kv[1]["rejetes"]), kv[0]),
    )
    for source, s in tri:
        entres = s["gardes"] + s["rejetes"]
        regles = ", ".join(f"{k} ×{v}" for k, v in sorted(s["regles"].items(), key=lambda x: -x[1]))
        lignes.append(
            f"| {source} | {entres} | {s['gardes']} | {s['rejetes']} | {_pct(s['rejetes'], entres)}"
            f" | {regles or '-'} |"
        )
    lignes += ["", "## Règles à regarder", ""]
    if stats.get("lourdes"):
        intro = (f"Règles qui retirent plus de {SEUIL_POIDS_SOURCE * 100:.0f} % d'une source "
                 f"(au moins {MIN_ENTREES_SOURCE} entrées). Lire les exemples avant de toucher au code.")
        lignes += [
            intro,
            "",
            "| Règle | Source | Rejets | Part | Nature | Exemples |",
            "|---|---|---:|---:|---|---|",
        ]
        for x in stats["lourdes"]:
            nature = ("doublon : attendu si le groupe partage ses dépêches" if x["doublon"]
                      else "règle de contenu : alerte par mail, à vérifier")
            exemples = " ; ".join(t[:60].replace("|", "/") for t in x.get("exemples", [])) or "-"
            lignes.append(
                f"| `{x['regle']}` | {x['source']} | {x['rejets']}/{x['entres']} | "
                f"{x['part'] * 100:.0f} % | {nature} | {exemples} |"
            )
    else:
        lignes.append(f"Aucune règle ne retire plus de {SEUIL_POIDS_SOURCE * 100:.0f} % d'une "
                      f"source (au moins {MIN_ENTREES_SOURCE} entrées).")
    lignes += ["", "## Les cinq rejets les plus fréquents", ""]
    if stats["top5"]:
        lignes += ["| Règle | Source | Nombre | Exemple | Pourquoi |", "|---|---|---:|---|---|"]
        for t in stats["top5"]:
            exemple = t["exemple"][:80].replace("|", "/")
            pourquoi = (t["detail"] or "").replace("|", "/")
            lignes.append(
                f"| `{t['regle']}` | {t['source']} | {t['nombre']} | {exemple} | {pourquoi} |"
            )
    else:
        lignes.append("Aucun rejet.")
    if stats.get("repris"):
        lignes += ["", "## Les articles les plus repris par d'autres titres", "",
                   "| Source | Titre | Reprises écartées |", "|---|---|---:|"]
        for a in stats["repris"]:
            lignes.append(
                f"| {a['source']} | {a['titre'][:80].replace('|', '/')} | {a['nb_reprises']} |"
            )
    if controles is not None:
        lignes += ["", "## Contrôles du dernier passage", "", "| Fait | État | Valeur | Seuil | Détail |",
                   "|---|---|---:|---:|---|"]
        for c in controles:
            etat = "OK" if c["ok"] else "**ÉCHEC**"
            lignes.append(
                f"| {c['nom']} | {etat} | {c['valeur']:g} | {c['seuil']:g} | {c['detail'] or ''} |"
            )
    return "\n".join(lignes) + "\n"


def ecrire_rapport(texte: str, dossier: Path, jour: date) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"qualite-{jour.isoformat()}.md"
    temporaire = chemin.with_suffix(".md.tmp")
    temporaire.write_text(texte, encoding="utf-8")
    temporaire.replace(chemin)  # écriture atomique : jamais de rapport à moitié écrit
    return chemin


# ---- Un passage complet ----
def passer(conn, racine: Path, maintenant: datetime | None = None) -> dict:
    """Nettoie les nouveaux items du brut. `conn` en autocommit : une transaction par passage."""
    maintenant = maintenant or datetime.now(timezone.utc)
    brut = lire_brut(racine)
    deja = ids_deja_traites(conn, [i["id"] for i in brut])
    nouveaux = [normaliser_article(i) for i in brut if i["id"] not in deja]
    with conn.transaction():
        gardes, rejetes = trier(
            nouveaux, cles_recentes(conn, maintenant), maintenant, extraits_recents(conn, maintenant)
        )
        passage_id = conn.execute(
            "INSERT INTO passages_qualite (debut, entres, gardes, rejetes)"
            " VALUES (%s, %s, %s, %s) RETURNING id",
            (maintenant, len(nouveaux), len(gardes), len(rejetes)),
        ).fetchone()[0]
        enregistrer(conn, passage_id, gardes, rejetes)
        reprises = compter_reprises(conn, rejetes, maintenant)
        purges = purger_retention(conn, maintenant)
        par_regle: dict[str, int] = {}
        for a in rejetes:
            par_regle[a["regle"]] = par_regle.get(a["regle"], 0) + 1
        bilan = {
            "evenement": "passage_qualite", "passage_id": passage_id,
            "lus_brut": len(brut), "entres": len(nouveaux), "gardes": len(gardes),
            "rejetes": len(rejetes), "par_regle": par_regle, "reprises": reprises,
            "purges": purges,
        }
        conn.execute(
            "UPDATE passages_qualite SET fin = now(), bilan = %s WHERE id = %s",
            (json.dumps(bilan), passage_id),
        )
    return bilan


def main() -> None:
    from gazette.controles import controler
    from gazette.db import connexion
    from gazette.journal import journaliser
    from gazette.migrations import appliquer
    from gazette.stockage import racine_brut

    with connexion(autocommit=True) as conn:
        appliquer(conn)
        bilan = passer(conn, racine_brut())
        journaliser(bilan)
        resultat = controler(conn, bilan["passage_id"])
    print(f"rapport : {resultat['rapport']}")


if __name__ == "__main__":
    main()
