"""Tests unitaires de la vectorisation et du clustering (TD 5 / TD 6)."""

from __future__ import annotations

from typing import Self

import pytest

from gazette.clustering import (
    calculer_hash_entree,
    calculer_metriques,
    completer_config,
    regrouper,
)
from gazette.embeddings import obtenir_embeddings, texte_article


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


def test_completer_config_stop_words() -> None:
    cfg = {"vectorizer": {"stop_words_fichier": "stopwords_fr.txt"}}
    contenu = "# Commentaire\nle\nla\nles\n"
    res = completer_config(cfg, lambda _nom: contenu)
    assert res["vectorizer"]["stop_words"] == ["le", "la", "les"]


def test_regrouper_clustering_pur() -> None:
    pytest.importorskip("numpy")
    articles = [{"id": f"art_{i}", "titre": f"Sujet {i}", "extrait": ""} for i in range(6)]
    matrice = [[1.0, 0.0]] * 3 + [[0.0, 1.0]] * 3
    textes = [a["titre"] for a in articles]

    def faux_clusterer(_textes: list[str], _matrice: object, _cfg: dict) -> tuple:
        labels = [0, 0, 0, 1, 1, 1]
        probas = [0.95] * 6
        mots = {0: ["budget", "vote", "loi"], 1: ["tempete", "meteo", "alerte"]}
        return labels, probas, mots

    res = regrouper(articles, matrice, textes, config={}, clusterer_fn=faux_clusterer)
    assert res["metriques"]["nb_themes"] == 2
    assert res["metriques"]["plus_gros_theme"] == 0.5
    assert "nb_grands_themes" not in res["metriques"]
    assert len(res["themes"]) == 2
    assert res["themes"][0]["nom"] == "budget / vote / loi"
    assert len(res["affectations"]) == 6


class _FauxCurseur:
    def __init__(self, store: dict[tuple[str, str], tuple[str, list[float]]]) -> None:
        self._store = store
        self._rows: list[tuple] = []

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str, params: tuple) -> None:
        sql_norm = " ".join(sql.split())
        if sql_norm.startswith("SELECT article_id, vecteur"):
            modele, ids = params
            self._rows = [
                (aid, vec, ver)
                for (aid, mod), (ver, vec) in self._store.items()
                if mod == modele and aid in ids
            ]
        elif sql_norm.startswith("INSERT INTO embeddings"):
            aid, modele, _dim, vec, ver = params
            self._store.setdefault((aid, modele), (ver, vec))

    def fetchall(self) -> list[tuple]:
        return self._rows


class _FauxConnexion:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], tuple[str, list[float]]] = {}

    def cursor(self) -> _FauxCurseur:
        return _FauxCurseur(self.store)


def test_obtenir_embeddings_et_cache_dix_articles() -> None:
    conn = _FauxConnexion()
    articles = [{"id": f"art_{i}", "titre": f"Titre {i}", "extrait": "Texte"} for i in range(10)]
    appels: list[list[str]] = []

    def faux_encodeur(textes: list[str]) -> list[list[float]]:
        appels.append(textes)
        return [[float(i), 0.5, 0.25] for i, _ in enumerate(textes)]

    vecs1, stats1 = obtenir_embeddings(conn, articles, modele="mini-lm", encodeur=faux_encodeur)
    assert len(vecs1) == 10
    assert stats1["nb_calcules"] == 10
    assert stats1["nb_cache"] == 0
    assert len(appels) == 1

    vecs2, stats2 = obtenir_embeddings(conn, articles, modele="mini-lm", encodeur=faux_encodeur)
    assert vecs2 == vecs1
    assert stats2["nb_calcules"] == 0
    assert stats2["nb_cache"] == 10
    assert len(appels) == 1