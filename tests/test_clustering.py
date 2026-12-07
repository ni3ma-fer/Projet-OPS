"""Tests unitaires de la vectorisation et du clustering (TD 5)."""

from __future__ import annotations

import pytest

from gazette.clustering import calculer_hash_entree, calculer_metriques
from gazette.embeddings import texte_article


def test_texte_article_et_hash() -> None:
    art1 = {"id": "a1", "titre": "Budget 2027", "extrait": "Vote lundi a l'Assemblee"}
    art2 = {"id": "a2", "titre": "Meteo France", "extrait": ""}

    assert texte_article(art1) == "Budget 2027 : Vote lundi a l'Assemblee"
    assert texte_article(art2) == "Meteo France"

    h1 = calculer_hash_entree([art1, art2])
    h2 = calculer_hash_entree([art2, art1])
    assert h1 == h2
    assert len(h1) == 16


def test_metriques_sans_silhouette_dix_articles() -> None:
    # 10 articles : 1 seul theme de 8 articles + 2 articles de bruit (-1)
    vecteurs = [[float(i)] for i in range(10)]
    labels = [0] * 8 + [-1, -1]

    metriques = calculer_metriques(vecteurs, labels)
    assert metriques["nb_themes"] == 1
    assert metriques["taille_mediane"] == 8.0
    assert metriques["part_bruit"] == 0.2
    assert metriques["silhouette"] is None


def test_metriques_clustering_dix_articles() -> None:
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(42)
    groupe_a = rng.normal(loc=1.0, scale=0.05, size=(4, 8))
    groupe_b = rng.normal(loc=-1.0, scale=0.05, size=(4, 8))
    bruit = rng.normal(loc=0.0, scale=1.0, size=(2, 8))
    vecteurs = np.vstack([groupe_a, groupe_b, bruit])
    labels = [0, 0, 0, 0, 1, 1, 1, 1, -1, -1]

    metriques = calculer_metriques(vecteurs, labels)
    assert metriques["nb_themes"] == 2
    assert metriques["taille_mediane"] == 4.0
    assert metriques["part_bruit"] == 0.2
    assert metriques["silhouette"] is not None
    assert metriques["silhouette"] > 0.5