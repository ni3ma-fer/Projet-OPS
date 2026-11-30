"""Sommeil d'une source : seuil de 3 echecs, duree de 6 h. Sans base (la CI n'a pas de PostgreSQL)."""

from datetime import datetime, timedelta, timezone

from gazette.catalogue import (
    MAJ_PASSAGE,
    SEUIL_SOMMEIL,
    SOMMEIL_HEURES,
    charger_sources,
    parametres_passage,
)
from gazette.sources import Resultat

MAINTENANT = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)


class FauxCurseur:
    def __init__(self, lignes):
        self.lignes = lignes

    def fetchall(self):
        return self.lignes


class FausseConnexion:
    """Garde la requete et ses parametres, renvoie des lignes fixes."""

    def __init__(self, lignes=()):
        self.lignes = list(lignes)
        self.appels = []

    def execute(self, sql, params=None):
        self.appels.append((sql, params))
        return FauxCurseur(self.lignes)


def test_seuil_et_duree_du_sommeil():
    assert SEUIL_SOMMEIL == 3
    assert SOMMEIL_HEURES == 6


def test_une_panne_transmet_le_seuil_de_3_a_la_requete():
    resultat = Resultat(slug="sud-ouest", code_http=403, erreur="HTTP 403")
    params = parametres_passage(resultat, "panne", "HTTP 403", MAINTENANT)
    assert params["statut"] == "panne"
    assert params["seuil"] == 3
    assert params["reussite"] is False
    # La regle vit dans le SQL : panne + echecs + 1 >= seuil => sommeil.
    assert "echecs_consecutifs + 1 >= %(seuil)s" in MAJ_PASSAGE
    assert "THEN 'sommeil'" in MAJ_PASSAGE


def test_un_succes_remet_le_compteur_a_zero():
    resultat = Resultat(slug="slate", code_http=200, items=[{"lien": "x"}])
    params = parametres_passage(resultat, "ok", None, MAINTENANT)
    assert params["statut"] == "ok"
    assert params["reussite"] is True
    assert "ELSE 0 END" in MAJ_PASSAGE


def test_une_source_en_sommeil_est_ignoree_pendant_6_h():
    conn = FausseConnexion()
    charger_sources(conn, maintenant=MAINTENANT)
    sql, (limite,) = conn.appels[0]
    assert "statut <> 'sommeil' OR derniere_tentative < %s" in sql
    assert limite == MAINTENANT - timedelta(hours=6)


def test_charger_sources_renvoie_les_champs_utiles():
    ligne = ("libe", "Libération", "https://exemple.test/rss", '"abc"', "Mon, 30 Nov 2026")
    sources = charger_sources(FausseConnexion([ligne]), maintenant=MAINTENANT)
    assert sources == [
        {
            "slug": "libe",
            "nom": "Libération",
            "url": "https://exemple.test/rss",
            "etag": '"abc"',
            "last_modified": "Mon, 30 Nov 2026",
        }
    ]
