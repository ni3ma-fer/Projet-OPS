"""Mesure (lecture seule) du dernier run publie, calculee comme feat/td6 : sur l'edition seule.

- silhouette sur les seuls articles des themes affiches (comparable au 0,46 de feat/td6) ;
- couverture : part des articles de la fenetre qui sont dans un theme affiche ;
- hors edition : 1 - couverture (bruit HDBSCAN + sujets non affiches).

    docker exec -i gazette-airflow python - < scripts/mesure_affiches.py
"""
import numpy as np
from sklearn.metrics import silhouette_score

from gazette.db import connexion

with connexion() as conn, conn.cursor() as cur:
    cur.execute("SELECT run_id FROM themes ORDER BY id DESC LIMIT 1")
    run_id = cur.fetchone()[0]
    cur.execute("SELECT nb_articles, silhouette, part_bruit FROM runs_clustering WHERE run_id = %s", (run_id,))
    nb_articles, sil_tous, bruit = cur.fetchone()
    cur.execute(
        """
        SELECT t.id, e.vecteur
        FROM themes t
        JOIN articles_themes a ON a.theme_id = t.id
        JOIN embeddings e ON e.article_id = a.article_id
        JOIN runs_clustering r ON r.run_id = t.run_id AND e.modele = r.modele_embed
        WHERE t.run_id = %s AND t.affiche
        """,
        (run_id,),
    )
    lignes = cur.fetchall()

labels = [int(t) for t, _ in lignes]
mat = np.vstack([np.asarray(v, dtype=np.float32) for _, v in lignes])
sil = silhouette_score(mat, labels, metric="cosine")
cov = len(labels) / nb_articles
print(f"run {run_id} : {nb_articles} articles dans la fenetre")
print(f"silhouette, tous les sujets (pipeline)      : {sil_tous}")
print(f"silhouette, themes affiches seulement       : {sil:.3f}  ({len(set(labels))} themes, {len(labels)} articles)")
print(f"couverture de l'edition                     : {cov:.1%}")
print(f"hors edition (bruit + sujets non affiches)  : {1 - cov:.1%}")
print(f"bruit HDBSCAN seul (pipeline)               : {bruit}")
