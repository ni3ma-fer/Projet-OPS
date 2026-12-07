"""Tests du module d'embeddings : vectorisation de 10 articles et cache en base (TD 5).

La base est simulee en memoire : la CI n'a pas de PostgreSQL, et ce qui compte ici est la
logique du cache (ne recalculer que ce qui manque), pas le SQL.
"""

from __future__ import annotations

from gazette.embeddings import obtenir_embeddings, texte_article

MODELE = "modele-test"


class FauxCurseur:
    """Imite les deux requetes utilisees par le cache : SELECT et INSERT ... DO NOTHING."""

    def __init__(self, base: dict) -> None:
        self.base = base
        self.lignes: list = []

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> bool:
        return False

    def execute(self, sql: str, params: tuple = ()) -> None:
        if sql.lstrip().upper().startswith("SELECT"):
            modele, ids = params
            self.lignes = [
                (article_id, vecteur, version)
                for (article_id, m), (vecteur, version) in self.base.items()
                if m == modele and article_id in ids
            ]
        else:
            article_id, modele, dimension, vecteur, version = params
            assert dimension == len(vecteur)
            self.base.setdefault((article_id, modele), (vecteur, version))

    def fetchall(self) -> list:
        return self.lignes


class FausseConnexion:
    def __init__(self) -> None:
        self.base: dict = {}

    def cursor(self) -> FauxCurseur:
        return FauxCurseur(self.base)


class EncodeurEspion:
    """Encodeur deterministe qui note les textes qu'on lui demande de vectoriser."""

    def __init__(self) -> None:
        self.appels: list[list[str]] = []

    def __call__(self, textes: list[str]) -> list[list[float]]:
        self.appels.append(list(textes))
        return [[float(len(t)), 1.0, 2.0] for t in textes]


def dix_articles() -> list[dict]:
    return [{"id": f"a{i}", "titre": f"Titre {i}", "extrait": f"Extrait {i}"} for i in range(10)]


def test_dix_articles_donnent_dix_vecteurs_de_meme_dimension() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    articles = dix_articles()

    vecteurs, stats = obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)

    assert set(vecteurs) == {a["id"] for a in articles}
    assert {len(v) for v in vecteurs.values()} == {3}
    assert stats["nb_total"] == 10
    assert stats["nb_calcules"] == 10
    assert stats["nb_cache"] == 0


def test_l_encodeur_recoit_titre_et_extrait() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    articles = dix_articles()

    obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)

    assert encodeur.appels == [[texte_article(a) for a in articles]]
    assert encodeur.appels[0][0] == "Titre 0 : Extrait 0"


def test_deuxieme_passage_lit_le_cache_sans_recalculer() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    articles = dix_articles()
    premiers, _ = obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)

    seconds, stats = obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)

    assert len(encodeur.appels) == 1  # pas de nouvel appel a l'encodeur
    assert stats["nb_cache"] == 10
    assert stats["nb_calcules"] == 0
    assert seconds == premiers


def test_seuls_les_nouveaux_articles_sont_vectorises() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    articles = dix_articles()
    obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)
    nouveaux = [{"id": "n1", "titre": "Nouveau", "extrait": ""}, *articles[:1]]

    vecteurs, stats = obtenir_embeddings(conn, nouveaux, MODELE, encodeur=encodeur)

    assert encodeur.appels[-1] == ["Nouveau"]
    assert stats["nb_calcules"] == 1
    assert stats["nb_cache"] == 1
    assert set(vecteurs) == {"n1", "a0"}


def test_le_cache_est_propre_a_chaque_modele() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    articles = dix_articles()
    obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)

    _, stats = obtenir_embeddings(conn, articles, "autre-modele", encodeur=encodeur)

    assert stats["nb_calcules"] == 10
    assert len(encodeur.appels) == 2


def test_la_version_est_tracee_meme_quand_tout_vient_du_cache() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    articles = dix_articles()
    _, premier = obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)

    _, second = obtenir_embeddings(conn, articles, MODELE, encodeur=encodeur)

    assert second["nb_calcules"] == 0
    assert premier["version_embed"] == "custom"
    assert second["version_embed"] == "custom"  # et non "cache" : on garde la vraie version


def test_vecteur_sans_version_enregistree_est_lu_comme_inconnu() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    conn.base[("a0", MODELE)] = ([1.0, 1.0, 2.0], None)  # ancien vecteur, avant la migration 005

    _, stats = obtenir_embeddings(conn, dix_articles()[:1], MODELE, encodeur=encodeur)

    assert stats["nb_cache"] == 1
    assert stats["version_embed"] == "inconnue"


def test_versions_melangees_sont_toutes_listees() -> None:
    conn, encodeur = FausseConnexion(), EncodeurEspion()
    conn.base[("a0", MODELE)] = ([1.0, 1.0, 2.0], "sentence-transformers==5.0.0")

    _, stats = obtenir_embeddings(conn, dix_articles()[:2], MODELE, encodeur=encodeur)

    assert stats["nb_cache"] == 1
    assert stats["nb_calcules"] == 1
    assert stats["version_embed"] == "custom + sentence-transformers==5.0.0"
