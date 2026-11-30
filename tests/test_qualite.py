"""Tests unitaires du module de nettoyage et qualite (TD 4)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from gazette.qualite import (
    empreinte_titre,
    evaluer_regles_unitaire,
    nettoyer_texte,
    normaliser_titre_comparaison,
    normaliser_url,
    similarite_jaccard,
    tokens_jaccard,
)

MAINTENANT = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)


def _article_valide(**overrides) -> dict:
    base = {
        "_slug": "le-monde",
        "source": "Le Monde",
        "lien": "https://www.lemonde.fr/politique/article-test.html?utm_source=rss#xtor=RSS",
        "titre": "Budget 2027 : les discussions reprennent au Parlement",
        "resume": "<p>Les deputes examinent le texte des lundi matin.</p>",
        "publie_le": (MAINTENANT - timedelta(hours=2)).isoformat(),
        "recupere_le": MAINTENANT.isoformat(),
        "rubrique": "Politique",
    }
    base.update(overrides)
    return base


def test_normalisation_texte_et_url() -> None:
    assert nettoyer_texte("  <p>L&#039;actualit&eacute;   du jour</p> ") == "L'actualité du jour"
    url = normaliser_url("https://www.lemonde.fr/actu/article.html/?utm_source=rss&id=42#top")
    assert url == "https://www.lemonde.fr/actu/article.html?id=42"


def test_article_valide_passe_toutes_les_regles() -> None:
    regle, propre = evaluer_regles_unitaire(_article_valide(), MAINTENANT)
    assert regle is None
    assert propre is not None
    assert propre["source_slug"] == "le-monde"
    assert propre["url_canonique"] == "https://www.lemonde.fr/politique/article-test.html"
    assert propre["resume"] == "Les deputes examinent le texte des lundi matin."


def test_regles_r00_a_r06() -> None:
    # R00 : titre trop court ou date dans le futur
    assert evaluer_regles_unitaire(_article_valide(titre="Trop court"), MAINTENANT)[0] == "R00_integrite_minimale"
    futur = (MAINTENANT + timedelta(hours=2)).isoformat()
    assert evaluer_regles_unitaire(_article_valide(publie_le=futur), MAINTENANT)[0] == "R00_integrite_minimale"

    # R01 : > 24h
    ancien = (MAINTENANT - timedelta(hours=25)).isoformat()
    assert evaluer_regles_unitaire(_article_valide(publie_le=ancien), MAINTENANT)[0] == "R01_hors_fenetre_24h"

    # R02 : programme TV
    url_tv = "https://tvmag.lefigaro.fr/programme-tv/people/article.html"
    assert evaluer_regles_unitaire(_article_valide(lien=url_tv), MAINTENANT)[0] == "R02_programme_tv"

    # R03 : quiz
    assert evaluer_regles_unitaire(_article_valide(titre="Quiz. Aurez-vous un sans-faute ?"), MAINTENANT)[0] == "R03_jeux_quiz"

    # R04 : podcast / video / photos
    assert evaluer_regles_unitaire(_article_valide(titre="PODCAST - Nos impressions sur le salon"), MAINTENANT)[0] == "R04_format_non_textuel"
    assert evaluer_regles_unitaire(_article_valide(titre="VIDÉO. Le résumé de la rencontre"), MAINTENANT)[0] == "R04_format_non_textuel"

    # R05 & R06 : rubriques
    assert evaluer_regles_unitaire(_article_valide(rubrique="Insolite"), MAINTENANT)[0] == "R05_rubrique_exclue"
    assert evaluer_regles_unitaire(_article_valide(rubrique="'O2 week-end'"), MAINTENANT)[0] == "R06_lifestyle_commercial"


def test_deduplication_exacte_et_jaccard() -> None:
    t1 = normaliser_titre_comparaison("Justice. Procès de Nicolas Sarkozy : le début de la fin")
    t2 = normaliser_titre_comparaison("justice. proces de nicolas sarkozy : le debut de la fin !")
    assert empreinte_titre(t1) == empreinte_titre(t2)

    toks_a = tokens_jaccard(
        normaliser_titre_comparaison("Procès de Nicolas Sarkozy au tribunal correctionnel de Paris"))
    toks_b = tokens_jaccard(
        normaliser_titre_comparaison("Procès de Nicolas Sarkozy au tribunal correctionnel de Paris lundi"))
    assert similarite_jaccard(toks_a, toks_b) >= 0.85