"""Tire 180 paires d'articles a annoter (fenetre du run cluster_20261201T133603Z).

30 paires par tranche de similarite MiniLM (0,2 a 1), pour avoir des cas faciles et des cas
difficiles. Ecrit data/paires_a_annoter.csv (titres et extraits, pour relire ; data/ n'est
pas versionne). La colonne meme_histoire se remplit a la main (1 ou 0) ; seuls les
identifiants et l'etiquette vont dans evaluation/paires-annotees.csv.

    docker exec -w /opt/airflow gazette-airflow python /opt/airflow/scripts/tirer_paires.py
"""
import csv
import random
from datetime import datetime

import numpy as np

from gazette.clustering import charger_articles_fenetre
from gazette.db import connexion
from gazette.embeddings import obtenir_embeddings

M = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
with connexion() as conn:
    arts, _, _ = charger_articles_fenetre(conn, datetime.fromisoformat("2026-12-01T13:36:03+00:00"), 24)
    vecs, _ = obtenir_embeddings(conn, arts, modele=M)
X = np.array([vecs[a["id"]] for a in arts], dtype=np.float32)
X /= np.linalg.norm(X, axis=1, keepdims=True)
S = X @ X.T
n = len(arts)
iu = np.triu_indices(n, 1)
sims = S[iu]
rng = random.Random(42)
bacs = [(0.2, 0.45), (0.45, 0.55), (0.55, 0.62), (0.62, 0.70), (0.70, 0.80), (0.80, 1.01)]
paires = []
for lo, hi in bacs:
    idx = np.where((sims >= lo) & (sims < hi))[0].tolist()
    for k in rng.sample(idx, 30):
        paires.append((int(iu[0][k]), int(iu[1][k]), float(sims[k])))
rng.shuffle(paires)
with open("/opt/airflow/data/paires_a_annoter.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["n", "id_a", "id_b", "sim_minilm", "source_a", "titre_a", "source_b", "titre_b", "extrait_a", "extrait_b", "meme_histoire"])
    for k, (i, j, s) in enumerate(paires, 1):
        a, b = arts[i], arts[j]
        w.writerow([k, a["id"], b["id"], round(s, 3), a["source"], a["titre"], b["source"], b["titre"],
                    a["extrait"][:160], b["extrait"][:160], ""])
print(len(paires), "paires")
