"""Mesure externe : BERTopic contre hierarchique, sur les 180 paires annotees (meme histoire ou non).

Fenetre fixe = celle des annotations (2026-12-01T13:36:03Z, 24 h). Les vecteurs E5 restent en memoire.
Le hierarchique recoit son MEILLEUR seuil (favorable a lui) ; BERTopic garde son reglage actuel.

    docker exec -i gazette-airflow python - < scripts/comparer_f1.py
"""
import csv
from datetime import datetime

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.cluster import AgglomerativeClustering

from gazette.clustering import charger_articles_fenetre, charger_config, executer_bertopic
from gazette.db import connexion
from gazette.embeddings import obtenir_embeddings, texte_article

FENETRE = datetime.fromisoformat("2026-12-01T13:36:03+00:00")
MINILM = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

cfg = charger_config()
with open("/tmp/paires.csv", encoding="utf-8") as f:
    paires = [(r["id_a"], r["id_b"], int(r["meme_histoire"])) for r in csv.DictReader(f, delimiter=";")]
with connexion() as conn:
    articles, _, _ = charger_articles_fenetre(conn, FENETRE, 24)
    vecs, _ = obtenir_embeddings(conn, articles, MINILM)

pos = {a["id"]: i for i, a in enumerate(articles)}
paires = [(a, b, v) for a, b, v in paires if a in pos and b in pos]
print(f"{len(articles)} articles dans la fenetre ; {len(paires)} paires retrouvees sur 180")
if len(paires) < 60:
    print("ATTENTION : trop peu de paires retrouvees, la mesure sera peu fiable.")
idx = [(pos[a], pos[b]) for a, b, _ in paires]
vrai = np.array([v == 1 for _, _, v in paires])
textes = [texte_article(a) for a in articles]
X_mini = np.array([vecs[a["id"]] for a in articles], dtype=np.float32)
st = SentenceTransformer("intfloat/multilingual-e5-base")
X_e5 = np.asarray(st.encode(["query: " + t for t in textes], batch_size=16, show_progress_bar=False),
                  dtype=np.float32)


def f1(labels):
    lab = list(labels)
    nxt = max(lab) + 1
    for i, g in enumerate(lab):          # un article sans groupe reste seul
        if g == -1:
            lab[i], nxt = nxt, nxt + 1
    pred = np.array([lab[a] == lab[b] for a, b in idx])
    vp = float((pred & vrai).sum())
    p = vp / pred.sum() if pred.sum() else 0.0
    r = vp / vrai.sum() if vrai.sum() else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    rng = np.random.default_rng(42)
    bs = []
    for _ in range(1000):
        k = rng.integers(0, len(vrai), len(vrai))
        pk, vk = pred[k], vrai[k]
        vpk = float((pk & vk).sum())
        pp = vpk / pk.sum() if pk.sum() else 0.0
        rr = vpk / vk.sum() if vk.sum() else 0.0
        bs.append(2 * pp * rr / (pp + rr) if pp + rr else 0.0)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    return p, r, f, lo, hi


def hier(X, seuil):
    brut = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                   distance_threshold=seuil).fit_predict(X)
    return brut                           # F1 sur paires : pas de filtre de taille


def affiche(nom, labels):
    p, r, f, lo, hi = f1(labels)
    print(f"{nom:<44} P={p:.2f} R={r:.2f} F1={f:.2f} [{lo:.2f}-{hi:.2f}]")


for nom, X, seuils in (("MiniLM", X_mini, (0.3, 0.4, 0.5, 0.6)), ("E5", X_e5, (0.10, 0.13, 0.16))):
    print(f"--- {nom} ---")
    affiche(f"BERTopic + {nom} (reglage actuel)", executer_bertopic(textes, X, cfg)[0])
    meilleur = max(seuils, key=lambda s: f1(hier(X, s))[2])
    for s in seuils:
        etoile = "  <- meilleur seuil" if s == meilleur else ""
        affiche(f"Hierarchique + {nom} seuil {s}", hier(X, s))
        if etoile:
            print(f"{'':<44}{etoile}")
    print()