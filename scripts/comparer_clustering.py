"""Compare trois approches de regroupement sur les memes articles (TD 5, reprise).

  A. KMeans   : il faut donner le nombre de groupes k, aucun article n'est ecarte.
  B. HDBSCAN  : trouve seul le nombre de groupes et accepte le bruit (-1).
  C. BERTopic : toute la chaine (UMAP + HDBSCAN + c-TF-IDF), celle du pipeline.

Les vecteurs viennent du cache `embeddings` : aucun modele n'est recharge.

Usage, depuis la racine du depot (Git Bash : MSYS_NO_PATHCONV evite la conversion de chemins) :

    MSYS_NO_PATHCONV=1 docker compose run --rm -v ./scripts:/app/scripts:ro \
        pipeline python /app/scripts/comparer_clustering.py

Le rapport (Markdown) sort sur la sortie standard ; pour le garder, rediriger vers un fichier
(le conteneur tourne sans root et n'ecrit pas dans le dossier data/ de l'hote) :

    MSYS_NO_PATHCONV=1 docker compose run --rm -T -v ./scripts:/app/scripts:ro \
        pipeline python /app/scripts/comparer_clustering.py > docs/comparatif-clustering.md
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from datetime import datetime, timezone

import numpy as np
from hdbscan import HDBSCAN
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from gazette.clustering import (
    calculer_hash_entree,
    calculer_metriques,
    charger_articles_fenetre,
    charger_config,
    executer_bertopic,
)
from gazette.db import connexion
from gazette.embeddings import lire_cache_embeddings, texte_article


def noms_par_cluster(textes: list[str], labels: list[int], mots_vides: list[str]) -> dict:
    """Nomme chaque groupe par ses 3 mots les plus discriminants (TF-IDF, 1 doc par groupe)."""
    groupes: dict[int, list[str]] = {}
    for texte, label in zip(textes, labels, strict=True):
        if label != -1:
            groupes.setdefault(label, []).append(texte)
    if not groupes:
        return {}
    ids = sorted(groupes)
    vectoriseur = TfidfVectorizer(stop_words=mots_vides or None, max_df=0.5)
    matrice = vectoriseur.fit_transform([" ".join(groupes[i]) for i in ids])
    mots = np.array(vectoriseur.get_feature_names_out())
    return {i: " / ".join(mots[np.argsort(-matrice[k].toarray()[0])[:3]]) for k, i in enumerate(ids)}


def resumer(nom, parametres, labels, vecteurs, noms, duree) -> tuple[list, str]:
    """Une ligne de tableau + les 5 plus gros groupes de l'approche."""
    m = calculer_metriques(vecteurs, labels)
    tailles = Counter(label for label in labels if label != -1)
    silhouette = "n/a" if m["silhouette"] is None else f"{m['silhouette']:.3f}"
    ligne = [
        nom, parametres, str(m["nb_themes"]), f"{m['taille_mediane']:.0f}",
        f"{m['part_bruit']:.1%}", silhouette, f"{duree:.1f} s",
    ]
    gros = "\n".join(
        f"* {noms.get(i, f'groupe {i}')} ({t} articles)" for i, t in tailles.most_common(5)
    )
    return ligne, f"### {nom}\n\n{gros}\n"


def main() -> None:
    cfg = charger_config()
    mots_vides = cfg["vectorizer"].get("stop_words") or []
    with connexion() as conn:
        articles, _, _ = charger_articles_fenetre(
            conn, datetime.now(timezone.utc), int(cfg.get("fenetre_heures", 24))
        )
        cache = lire_cache_embeddings(conn, [a["id"] for a in articles], cfg["embeddings"]["modele"])
    articles = [a for a in articles if a["id"] in cache]  # meme jeu pour les 3 approches
    textes = [texte_article(a) for a in articles]
    matrice = np.array([cache[a["id"]] for a in articles], dtype=np.float32)
    n = len(articles)
    hash_entree = calculer_hash_entree(articles)
    print(f"{n} articles, hash_entree {hash_entree}", file=sys.stderr)

    lignes, details = [], []

    # A. KMeans : k impose (regle simple : racine de n/2)
    k = max(2, round((n / 2) ** 0.5))
    debut = time.perf_counter()
    labels = [int(x) for x in KMeans(n_clusters=k, n_init=10, random_state=42).fit_predict(matrice)]
    duree = time.perf_counter() - debut
    ligne, detail = resumer(
        "A. KMeans", f"k={k} (impose)", labels, matrice, noms_par_cluster(textes, labels, mots_vides), duree
    )
    lignes.append(ligne)
    details.append(detail)

    # B. HDBSCAN seul, directement sur les vecteurs normalises (sans reduction de dimension)
    hdb = cfg["hdbscan"]
    debut = time.perf_counter()
    labels = [
        int(x)
        for x in HDBSCAN(
            min_cluster_size=int(hdb["min_cluster_size"]), min_samples=int(hdb["min_samples"])
        ).fit_predict(normalize(matrice))
    ]
    duree = time.perf_counter() - debut
    ligne, detail = resumer(
        "B. HDBSCAN seul", f"min_cluster_size={hdb['min_cluster_size']}", labels, matrice,
        noms_par_cluster(textes, labels, mots_vides), duree,
    )
    lignes.append(ligne)
    details.append(detail)

    # C. BERTopic : meme fonction que le pipeline
    debut = time.perf_counter()
    labels, _, mots = executer_bertopic(textes, matrice, cfg)
    duree = time.perf_counter() - debut
    noms = {i: " / ".join(m[:3]) for i, m in mots.items()}
    ligne, detail = resumer(
        "C. BERTopic", "UMAP + HDBSCAN + c-TF-IDF (config/clustering.yaml)", labels, matrice, noms, duree
    )
    lignes.append(ligne)
    details.append(detail)

    entete = ["Approche", "Paramètres", "Thèmes", "Taille médiane", "Bruit", "Silhouette", "Durée"]
    tableau = ["| " + " | ".join(entete) + " |", "|" + "---|" * len(entete)]
    tableau += ["| " + " | ".join(ligne) + " |" for ligne in lignes]
    maintenant = datetime.now(timezone.utc)
    rapport = (
        f"# Comparatif des approches de regroupement ({maintenant:%Y-%m-%d})\n\n"
        f"{n} articles des dernières 24 h, `hash_entree` = `{hash_entree}`, "
        f"mêmes vecteurs pour les trois approches.\n\n" + "\n".join(tableau)
        + "\n\n## Les 5 plus gros thèmes de chaque approche\n\n" + "\n".join(details)
    )
    sys.stdout.reconfigure(encoding="utf-8")
    print(rapport)


if __name__ == "__main__":
    main()
