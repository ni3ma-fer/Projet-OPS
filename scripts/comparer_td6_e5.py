"""Compare BERTopic et regroupement hierarchique, avec MiniLM et E5, sur les memes articles.

Les vecteurs E5 sont calcules en memoire pour ce test (rien n'est ecrit dans le cache).

    docker exec -i gazette-airflow python - < scripts/comparer_td6_e5.py
"""
import time
from collections import Counter
from datetime import datetime, timezone

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.cluster import AgglomerativeClustering

from gazette.clustering import (
    calculer_metriques,
    charger_articles_fenetre,
    charger_config,
    executer_bertopic,
)
from gazette.db import connexion
from gazette.embeddings import lire_cache_embeddings, texte_article

cfg = charger_config()
with connexion() as conn:
    articles, _, _ = charger_articles_fenetre(
        conn, datetime.now(timezone.utc), int(cfg.get("fenetre_heures", 24))
    )
    cache = lire_cache_embeddings(conn, [a["id"] for a in articles], cfg["embeddings"]["modele"])
articles = [a for a in articles if a["id"] in cache]
textes = [texte_article(a) for a in articles]
mat_mini = np.array([cache[a["id"]] for a in articles], dtype=np.float32)
n = len(articles)
print(f"{n} articles\n")

debut = time.perf_counter()
st = SentenceTransformer("intfloat/multilingual-e5-base")
mat_e5 = np.asarray(
    st.encode(["query: " + t for t in textes], batch_size=32, show_progress_bar=False),
    dtype=np.float32,
)
print(f"E5 : {mat_e5.shape[1]} dimensions, calcule en {time.perf_counter() - debut:.0f} s\n")


def ligne(nom, mat, labels):
    m = calculer_metriques(mat, labels)
    sil = "n/a" if m["silhouette"] is None else f"{m['silhouette']:.3f}"
    print(f"{nom:<40} groupes={m['nb_themes']:>4}  mediane={m['taille_mediane']:>4.0f}  "
          f"non ranges={m['part_bruit']:>5.1%}  silhouette={sil}")


def hierarchique(mat, seuil):
    brut = AgglomerativeClustering(
        n_clusters=None, metric="cosine", linkage="average", distance_threshold=seuil
    ).fit_predict(mat)
    tailles = Counter(brut)
    return [int(g) if tailles[g] >= 3 else -1 for g in brut]


for nom, mat, seuils in (
    ("MiniLM", mat_mini, (0.5, 0.6, 0.7)),
    ("E5", mat_e5, (0.10, 0.13, 0.16, 0.20, 0.25)),
):
    print(f"--- {nom} ---")
    labels, _, _ = executer_bertopic(textes, mat, cfg)
    ligne(f"BERTopic + {nom}", mat, [int(x) for x in labels])
    for s in seuils:
        ligne(f"Hierarchique {nom} seuil {s}", mat, hierarchique(mat, s))
    print()