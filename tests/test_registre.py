"""Registre des versions et retour arrière sur un vrai PostgreSQL (TD 6).

Lancé seulement si TEST_DATABASE_URL est défini (pas de base dans la CI) :

    TEST_DATABASE_URL=postgresql://gazette:...@localhost:5432/gazette pytest tests/test_registre.py

Chaque test travaille dans un schéma jetable, supprimé à la fin.
"""

from __future__ import annotations

import os
import uuid

import pytest

from gazette import registre

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL non défini")


@pytest.fixture
def conn():
    import psycopg

    from gazette.migrations import appliquer

    schema = f"test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {schema}")
        c.execute(f"SET search_path TO {schema}")
        appliquer(c)
        try:
            yield c
        finally:
            c.execute(f"DROP SCHEMA {schema} CASCADE")


def cfg(version: str, taille: int = 4) -> dict:
    return {"version": version, "embeddings": {"modele": "m"}, "hdbscan": {"min_cluster_size": taille}}


def test_synchroniser_enregistre_une_seule_fois(conn) -> None:
    assert registre.synchroniser(conn, cfg("1.0.0"))["action"] == "enregistree"
    assert registre.synchroniser(conn, cfg("1.0.0"))["action"] == "connue"
    # mêmes numéro, autres paramètres : refusé, rien ne change
    assert registre.synchroniser(conn, cfg("1.0.0", taille=8))["action"] == "conflit"
    assert registre.candidat(conn)["version"] == "1.0.0"


def test_promotion_puis_retour_arriere_aller_retour(conn) -> None:
    registre.synchroniser(conn, cfg("1.0.0"))
    registre.promouvoir(conn, "1.0.0", "test")
    registre.synchroniser(conn, cfg("1.1.0", taille=6))
    registre.promouvoir(conn, "1.1.0", "test")
    assert registre.version_en_service(conn)["version"] == "1.1.0"
    assert registre.lire(conn, "1.0.0")["statut"] == "retiree"

    # retour à la précédente…
    r = registre.retour_arriere(conn, "test", "essai du retour arrière")
    assert (r["precedente"], r["version"]) == ("1.1.0", "1.0.0")
    assert registre.version_en_service(conn)["parametres"]["hdbscan"]["min_cluster_size"] == 4
    # …puis à l'actuelle
    r = registre.retour_arriere(conn, "test", "retour à l'actuelle")
    assert r["version"] == "1.1.0"

    # le fichier décrit toujours 1.1.0 : la synchro ne la ré-enregistre pas
    assert registre.synchroniser(conn, cfg("1.1.0", taille=6))["action"] == "connue"
    actions = [h[2] for h in registre.historique(conn)]
    assert actions.count("retour_arriere") == 2


def test_une_seule_production(conn) -> None:
    import psycopg

    registre.synchroniser(conn, cfg("1.0.0"))
    registre.promouvoir(conn, "1.0.0", "test")
    registre.synchroniser(conn, cfg("2.0.0", taille=9))
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("UPDATE versions_modele SET statut = 'production' WHERE version = '2.0.0'")


def test_candidate_recalee(conn) -> None:
    registre.synchroniser(conn, cfg("1.0.0"))
    registre.recaler(conn, "1.0.0", "pipeline", "part_bruit")
    assert registre.candidat(conn) is None
    assert registre.lire(conn, "1.0.0")["statut"] == "recalee"
