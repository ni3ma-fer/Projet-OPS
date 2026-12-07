"""Compare BERTopic et regroupement hierarchique sur les memes articles et les memes vecteurs MiniLM.

    docker exec -i gazette-airflow python - < scripts/comparer_td6.py
"""
from collections import Counter
from datetime import datetime, timezone

import numpy as np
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
mat = np.array([cache[a["id"]] for a in articles], dtype=np.float32)
n = len(articles)
print(f"{n} articles, modele {cfg['embeddings']['modele']}\n")


def ligne(nom, labels):
    m = calculer_metriques(mat, labels)
    sil = "n/a" if m["silhouette"] is None else f"{m['silhouette']:.3f}"
    print(f"{nom:<38} groupes={m['nb_themes']:>4}  mediane={m['taille_mediane']:>4.0f}  "
          f"non ranges={m['part_bruit']:.1%}  silhouette={sil}")


# 1. BERTopic (celui du pipeline)
labels_b, _, _ = executer_bertopic(textes, mat, cfg)
ligne("BERTopic (pipeline)", [int(x) for x in labels_b])

# 2. Hierarchique cosinus, comme feat/td6, avec MiniLM (seuil 0,40 recale pour MiniLM)
for seuil in (0.50, 0.60, 0.70, 0.80):
    brut = AgglomerativeClustering(
        n_clusters=None, metric="cosine", linkage="average", distance_threshold=seuil
    ).fit_predict(mat)
    tailles = Counter(brut)
    labels_h = [int(g) if tailles[g] >= 3 else -1 for g in brut]  # groupes de moins de 3 = non ranges
    ligne(f"Hierarchique seuil {seuil} (>=3 articles)", labels_h)