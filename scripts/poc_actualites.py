"""POC des actualités du jour : quelle méthode regroupe le mieux les articles d'une même histoire ?

Mesure sur des paires d'articles annotées à la main (evaluation/paires-annotees.csv :
1 = même histoire, 0 = histoires différentes). Pour chaque méthode et chaque seuil, on
regroupe tous les articles de la fenêtre, puis on regarde chaque paire annotée :

* la méthode dit « même histoire » si les deux articles finissent dans le même groupe ;
* précision = parmi les paires qu'elle met ensemble, la part qui raconte vraiment la même histoire ;
* rappel    = parmi les paires « même histoire », la part qu'elle met ensemble ;
* F1        = moyenne harmonique des deux.

Les intervalles de confiance à 95 % viennent d'un bootstrap (1 000 tirages des paires avec remise).

Les paires ont été tirées par tranches de similarité MiniLM (30 par tranche, de 0,2 à 1) : le
jeu sur-représente les cas difficiles (similarité moyenne). Les chiffres comparent les méthodes
entre elles ; ce ne sont pas des taux d'erreur sur une journée entière.

    docker exec -w /opt/airflow gazette-airflow python /opt/airflow/scripts/poc_actualites.py
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

from gazette.clustering import (
    charger_articles_fenetre,
    charger_config,
    entites,
    grouper_articles,
    regrouper_actualites,
)
from gazette.db import connexion
from gazette.embeddings import obtenir_embeddings

RACINE = Path(__file__).resolve().parents[1]
FENETRE = datetime.fromisoformat("2026-12-01T13:36:03+00:00")   # run cluster_20261201T133603Z
MINILM = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
E5 = "intfloat/multilingual-e5-base"
TIRAGES = 1000


def charger_paires(chemin: Path) -> list[tuple[str, str, int]]:
    with chemin.open(encoding="utf-8") as f:
        return [(r["id_a"], r["id_b"], int(r["meme_histoire"]))
                for r in csv.DictReader(f, delimiter=";")]


def scores(pred: np.ndarray, vrai: np.ndarray) -> tuple[float, float, float]:
    vp = float((pred & vrai).sum())
    p = vp / pred.sum() if pred.sum() else 0.0
    r = vp / vrai.sum() if vrai.sum() else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def avec_ic(pred: np.ndarray, vrai: np.ndarray, rng: np.random.Generator) -> dict:
    p, r, f = scores(pred, vrai)
    tirages = np.array([scores(pred[k], vrai[k])
                        for k in (rng.integers(0, len(vrai), len(vrai)) for _ in range(TIRAGES))])
    bas, haut = np.percentile(tirages, [2.5, 97.5], axis=0)
    return {"precision": p, "rappel": r, "f1": f,
            "ic_precision": [bas[0], haut[0]], "ic_rappel": [bas[1], haut[1]], "ic_f1": [bas[2], haut[2]]}


def predire(groupes: list[list[int]], paires_idx: list[tuple[int, int]]) -> np.ndarray:
    groupe_de = {}
    for g, idx in enumerate(groupes):
        for i in idx:
            groupe_de[i] = g
    return np.array([groupe_de[a] == groupe_de[b] for a, b in paires_idx])


def main() -> int:
    cfg = charger_config(RACINE / "config" / "clustering.yaml")
    stop = set(cfg["vectorizer"].get("stop_words") or [])
    paires = charger_paires(RACINE / "evaluation" / "paires-annotees.csv")
    with connexion() as conn:
        articles, _, _ = charger_articles_fenetre(conn, FENETRE, 24)
        vecs_minilm, _ = obtenir_embeddings(conn, articles, MINILM)
        vecs_e5, _ = obtenir_embeddings(conn, articles, E5, batch_size=16)
    position = {a["id"]: i for i, a in enumerate(articles)}
    paires = [(a, b, v) for a, b, v in paires if a in position and b in position]
    paires_idx = [(position[a], position[b]) for a, b, _ in paires]
    vrai = np.array([v == 1 for _, _, v in paires])
    ents = [entites(f"{a['titre']} {a['extrait']}", stop) for a in articles]

    def matrice(vecs: dict) -> np.ndarray:
        X = np.array([vecs[a["id"]] for a in articles], dtype=np.float32)
        return X / np.linalg.norm(X, axis=1, keepdims=True)

    X = {"MiniLM": matrice(vecs_minilm), "E5": matrice(vecs_e5)}
    rng = np.random.default_rng(42)

    essais = []
    for t in (0.30, 0.35, 0.40, 0.45, 0.50, 0.55):
        essais.append(("A. MiniLM (3.0.0)", "MiniLM", {"seuil_distance": t}))
    for t in (0.10, 0.11, 0.12, 0.13, 0.14, 0.16, 0.18, 0.20):
        essais.append(("B. E5-base", "E5", {"seuil_distance": t}))
    for w in (0.3, 0.5):
        for t in (0.40, 0.45, 0.50, 0.55, 0.60):
            essais.append((f"C. MiniLM + noms propres (poids {w})", "MiniLM",
                           {"seuil_distance": t, "poids_entites": w}))
    for w in (0.3, 0.5):
        for t in (0.25, 0.30, 0.35, 0.40):
            essais.append((f"D. E5 + noms propres (poids {w})", "E5",
                           {"seuil_distance": t, "poids_entites": w}))

    resultats = []
    for nom, emb, act in essais:
        groupes = grouper_articles(X[emb], ents, act)
        r = avec_ic(predire(groupes, paires_idx), vrai, rng)
        resultats.append({"methode": nom, "embedding": emb, "parametres": act, **r})
        print(f"{nom:<38} {json.dumps(act):<48} P {r['precision']:.2f} R {r['rappel']:.2f} "
              f"F1 {r['f1']:.2f} [{r['ic_f1'][0]:.2f}-{r['ic_f1'][1]:.2f}]", flush=True)

    # E. la fusion des histoires coupées, sur le meilleur réglage de chaque famille
    meilleurs = {}
    for r in resultats:
        fam = r["methode"][0]
        if fam not in meilleurs or r["f1"] > meilleurs[fam]["f1"]:
            meilleurs[fam] = r
    for fam, base in sorted(meilleurs.items()):
        for seuil in (0.70, 0.75, 0.80, 0.85):
            for communs in (1, 2):
                act = {**base["parametres"], "fusion": {"seuil": seuil, "noms_propres_communs": communs}}
                groupes = grouper_articles(X[base["embedding"]], ents, act)
                r = avec_ic(predire(groupes, paires_idx), vrai, rng)
                nom = f"E. {fam} + fusion"
                resultats.append({"methode": nom, "embedding": base["embedding"], "parametres": act, **r})
                print(f"{nom:<38} {json.dumps(act):<48} P {r['precision']:.2f} R {r['rappel']:.2f} "
                      f"F1 {r['f1']:.2f} [{r['ic_f1'][0]:.2f}-{r['ic_f1'][1]:.2f}]", flush=True)

    # --- 1. L'écart avec la 3.0.0 est-il réel ? Bootstrap apparié (mêmes paires tirées) ---
    gagnant = max(resultats, key=lambda r: (r["f1"], r["precision"]))
    reference = next(r for r in resultats
                     if r["methode"].startswith("A.") and r["parametres"] == {"seuil_distance": 0.4})
    pred_g = predire(grouper_articles(X[gagnant["embedding"]], ents, gagnant["parametres"]), paires_idx)
    pred_r = predire(grouper_articles(X["MiniLM"], ents, reference["parametres"]), paires_idx)
    ecarts = []
    for _ in range(TIRAGES):
        k = rng.integers(0, len(vrai), len(vrai))
        ecarts.append(scores(pred_g[k], vrai[k])[2] - scores(pred_r[k], vrai[k])[2])
    ecarts = np.array(ecarts)
    ecart = {"f1_gagnant": gagnant["f1"], "f1_reference": reference["f1"],
             "ecart": gagnant["f1"] - reference["f1"],
             "ic_ecart": np.percentile(ecarts, [2.5, 97.5]).tolist(),
             "part_tirages_gagnant_meilleur": float((ecarts > 0).mean())}
    print(f"\ngagnant : {gagnant['methode']} {json.dumps(gagnant['parametres'])}")
    print(f"écart de F1 avec la 3.0.0 : {ecart['ecart']:+.3f}, IC 95 % "
          f"[{ecart['ic_ecart'][0]:+.3f} ; {ecart['ic_ecart'][1]:+.3f}], gagnant meilleur dans "
          f"{ecart['part_tirages_gagnant_meilleur']:.0%} des tirages")

    # --- 2. Probabilité « même histoire » selon la similarité (régression logistique) ---
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_predict

    Xg = X[gagnant["embedding"]]
    sim = np.array([float(Xg[a] @ Xg[b]) for a, b in paires_idx]).reshape(-1, 1)
    logit = LogisticRegression(C=1e4).fit(sim, vrai)
    a_coef, b_coef = float(logit.coef_[0][0]), float(logit.intercept_[0])
    # fiabilité : probabilités prédites en validation croisée (5 plis), comparées au réel
    proba_cv = cross_val_predict(LogisticRegression(C=1e4), sim, vrai, cv=5,
                                 method="predict_proba")[:, 1]
    fiabilite = []
    for bas, haut in ((0, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 0.9), (0.9, 1.01)):
        m = (proba_cv >= bas) & (proba_cv < haut)
        if m.any():
            fiabilite.append({"tranche": [bas, min(haut, 1.0)], "nb": int(m.sum()),
                              "proba_moyenne": float(proba_cv[m].mean()),
                              "part_reelle": float(vrai[m].mean())})
    seuil_50 = -b_coef / a_coef
    print(f"P(même histoire) = 1 / (1 + exp(-({a_coef:.2f} × sim {b_coef:+.2f}))) ; "
          f"50 % à sim = {seuil_50:.3f}")
    for f in fiabilite:
        print(f"  prédit {f['tranche'][0]:.2f}-{f['tranche'][1]:.2f} : {f['nb']:3d} paires, "
              f"prédit {f['proba_moyenne']:.0%}, réel {f['part_reelle']:.0%}")

    # --- 3. Le réglage gagnant sur trois journées : nombre d'actualités, confiance ---
    act_g = {**cfg["actualites"], **gagnant["parametres"],
             "confiance": {"a": a_coef, "b": b_coef, "haute": 0.9, "moyenne": 0.75}}
    cfg_g = {**cfg, "actualites": act_g}
    jours = []
    for fin in ("2026-11-29T22:00:00+00:00", "2026-11-30T22:00:00+00:00", FENETRE.isoformat()):
        with connexion() as conn:
            arts_j, _, _ = charger_articles_fenetre(conn, datetime.fromisoformat(fin), 24)
            vecs_j, _ = obtenir_embeddings(conn, arts_j, gagnant_modele(gagnant), batch_size=16)
        Xj = np.array([vecs_j[a["id"]] for a in arts_j], dtype=np.float32)
        res = regrouper_actualites(arts_j, Xj, [a["titre"] for a in arts_j], cfg_g)
        th = res["themes"]
        jour = {"fin_fenetre": fin, "nb_articles": len(arts_j), "nb_actualites": len(th),
                "nb_candidats": res["metriques"]["nb_candidats"],
                "plus_gros_theme": res["metriques"]["plus_gros_theme"],
                "cohesion_min": res["metriques"]["cohesion_min"],
                "score_min": min(t["score_confiance"] for t in th) if th else None,
                "niveaux": {n: sum(t["confiance"] == n for t in th) for n in ("haute", "moyenne", "faible")},
                "actualites": [{k: t[k] for k in ("topic_num", "nom", "nb_sources", "taille", "cohesion",
                                                  "score_confiance", "confiance")} for t in th]}
        jours.append(jour)
        print(f"{fin[:13]} : {len(arts_j)} articles -> {len(th)} actualités "
              f"({jour['nb_candidats']} candidates), plus grosse {jour['plus_gros_theme']}, "
              f"cohésion min {jour['cohesion_min']}, score min {jour['score_min']}, {jour['niveaux']}")

    # --- 4. Sur la fenêtre annotée : paires mises dans une même actualité publiée ---
    res = regrouper_actualites(articles, Xg, [a["titre"] for a in articles], cfg_g)
    actu_de = {x["article_id"]: x["topic_num"] for x in res["affectations"]}
    niveau = {t["topic_num"]: t["confiance"] for t in res["themes"]}
    par_niveau: dict[str, list[bool]] = {}
    for a, b, v in paires:
        if a in actu_de and actu_de.get(a) == actu_de.get(b):
            par_niveau.setdefault(niveau[actu_de[a]], []).append(v == 1)
    for n, juste in par_niveau.items():
        print(f"  actualités de confiance {n} : {sum(juste)}/{len(juste)} paires annotées justes")

    sortie = RACINE / "data" / "poc_actualites.json"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(json.dumps({
        "fenetre_fin": FENETRE.isoformat(), "nb_articles": len(articles), "nb_paires": len(paires),
        "nb_positives": int(vrai.sum()), "resultats": resultats, "gagnant": gagnant,
        "ecart_avec_3_0_0": ecart,
        "calibration": {"a": a_coef, "b": b_coef, "sim_a_50_pourcent": seuil_50,
                        "fiabilite_validation_croisee": fiabilite},
        "jours": jours,
        "paires_par_niveau": {n: [sum(j), len(j)] for n, j in par_niveau.items()},
    }, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(f"résultats : {sortie}")
    return 0


def gagnant_modele(gagnant: dict) -> str:
    return E5 if gagnant["embedding"] == "E5" else MINILM


if __name__ == "__main__":
    sys.exit(main())
