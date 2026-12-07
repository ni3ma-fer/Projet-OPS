"""Diagnostic (lecture seule) : cohesion de chaque theme du dernier run publie.

cohesion = similarite cosinus moyenne entre les articles d'un theme et le centre du theme.
Un theme precis (une histoire) a une cohesion haute ; un fourre-tout, une cohesion basse.

    docker exec -i gazette-airflow python - < scripts/diag_cohesion.py
"""
import numpy as np

from gazette.db import connexion

with connexion() as conn, conn.cursor() as cur:
    cur.execute("SELECT run_id FROM themes ORDER BY id DESC LIMIT 1")
    run_id = cur.fetchone()[0]
    cur.execute(
        """
        SELECT t.rang, t.nom, t.taille, e.vecteur
        FROM themes t
        JOIN articles_themes a ON a.theme_id = t.id
        JOIN embeddings e ON e.article_id = a.article_id
        JOIN runs_clustering r ON r.run_id = t.run_id AND e.modele = r.modele_embed
        WHERE t.run_id = %s AND t.affiche
        """,
        (run_id,),
    )
    lignes = cur.fetchall()

par_theme = {}
for rang, nom, taille, vec in lignes:
    par_theme.setdefault((rang, nom, taille), []).append(np.asarray(vec, dtype=np.float32))

print(f"run {run_id}")
print(f"{'rang':>4}  {'cohesion':>8}  {'taille':>6}  nom")
for (rang, nom, taille), vecs in sorted(par_theme.items()):
    m = np.vstack(vecs)
    m = m / np.linalg.norm(m, axis=1, keepdims=True)
    centre = m.mean(axis=0)
    centre /= np.linalg.norm(centre)
    print(f"{rang:>4}  {float((m @ centre).mean()):8.3f}  {taille:>6}  {nom}")
