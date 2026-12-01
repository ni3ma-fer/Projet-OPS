"""Actualités du jour, version 3.1.0 : noms propres, fusion, titre de une, confiance, suivi,
affichage. Logique pure, sans base."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from gazette.actualites import libelle_suivi, page_html, texte_terminal
from gazette.clustering import (
    choisir_titre,
    entites,
    nettoyer_titre,
    niveau_confiance,
    relier_actualites,
)


def test_entites_noms_propres_sans_elisions_ni_mots_vides() -> None:
    e = entites("Législatives en Espagne : l’Espagne de Pedro Sánchez et d’Alberto Núñez Feijóo",
                {"en", "et"})
    assert {"espagne", "pedro", "sánchez", "alberto", "núñez", "feijóo"} <= e
    assert "l" not in e and "législatives" in e   # majuscule de début de phrase : gardée, l'IDF la neutralise


def test_similarite_entites_pondere_les_noms_rares() -> None:
    np = pytest.importorskip("numpy")
    from gazette.clustering import similarite_entites

    ents = [{"sánchez", "espagne"}, {"sánchez", "vox"}, {"france"}, {"france"}, {"france", "vox"}]
    s = similarite_entites(ents)
    assert s.shape == (5, 5)
    assert s[0, 1] > 0 and s[0, 2] == 0
    assert np.allclose(s, s.T)


def test_fusion_recolle_une_histoire_coupee_en_deux() -> None:
    np = pytest.importorskip("numpy")
    from gazette.clustering import fusionner_groupes

    X = np.array([[1, 0, 0], [0.98, 0.2, 0], [0.9, 0.43, 0], [0.88, 0.47, 0], [0, 0, 1], [0, 0.1, 1]],
                 dtype=np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    ents = [{"riner"}, {"riner", "ukraine"}, {"riner"}, {"riner"}, {"kiev"}, {"kiev"}]
    groupes = fusionner_groupes([[0, 1], [2, 3], [4, 5]], X, ents, seuil=0.9, min_communes=1)
    assert sorted(map(sorted, groupes)) == [[0, 1, 2, 3], [4, 5]]
    # sans nom propre commun, pas de fusion même si les centres sont proches
    ents2 = [{"a"}, {"a"}, {"b"}, {"b"}, {"kiev"}, {"kiev"}]
    assert len(fusionner_groupes([[0, 1], [2, 3], [4, 5]], X, ents2, 0.9, 1)) == 3


@pytest.mark.parametrize(
    ("brut", "propre"),
    [
        ("Savoie. Un restaurant d'altitude condamné à 10 000 euros", "Un restaurant d'altitude condamné à 10 000 euros"),
        ("VIDÉO. Le 200 m 4 nages de Léon Marchand", "Le 200 m 4 nages de Léon Marchand"),
        ("Saône-et-Loire. Grève du 1er décembre", "Grève du 1er décembre"),
        ("EDITORIAL. Affaire Sarkozy : la honte et le courage", "Affaire Sarkozy : la honte et le courage"),
        ("Nicolas Sarkozy condamné en appel", "Nicolas Sarkozy condamné en appel"),
    ],
)
def test_nettoyer_titre(brut: str, propre: str) -> None:
    assert nettoyer_titre(brut) == propre


def test_choisir_titre_evite_les_directs() -> None:
    arts = [{"titre": "EN DIRECT Guerre en Ukraine : suivez la journée"},
            {"titre": "Guerre en Ukraine. Kiev bombardée en plein jour, plusieurs morts"}]
    titre, i = choisir_titre(arts, [0, 1])
    assert i == 1 and titre == "Kiev bombardée en plein jour, plusieurs morts"


def test_niveau_confiance() -> None:
    seuils = {"haute": 0.87, "moyenne": 0.83}
    assert niveau_confiance(0.91, seuils) == "haute"
    assert niveau_confiance(0.85, seuils) == "moyenne"
    assert niveau_confiance(0.80, seuils) == "faible"
    assert niveau_confiance(0.9, None) is None


def test_relier_actualites_dans_la_journee_et_le_lendemain() -> None:
    t0 = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
    anciennes = [
        {"suivi_id": "S1", "premiere_vue": t0, "taille": 20, "articles": {"a", "b", "c", "d"},
         "mots_cles": ["sarkozy", "libyen", "appel"]},
        {"suivi_id": "S2", "premiere_vue": t0, "taille": 8, "articles": {"x", "y", "z"},
         "mots_cles": ["marchand", "record", "bassin"]},
    ]
    nouvelles = [
        {"topic_num": 1, "articles": {"a", "b", "c", "e"}, "mots_cles": ["sarkozy", "cassation"]},
        {"topic_num": 2, "articles": {"m", "n", "o"}, "mots_cles": ["marchand", "record", "bassin", "or"]},
        {"topic_num": 3, "articles": {"p", "q", "r"}, "mots_cles": ["pandas", "beauval"]},
    ]
    liens = relier_actualites(nouvelles, anciennes)
    assert liens[1]["suivi_id"] == "S1"          # mêmes articles (dans la journée)
    assert liens[2]["suivi_id"] == "S2"          # mêmes mots-clés (le lendemain, articles nouveaux)
    assert liens[2]["taille_precedente"] == 8
    assert 3 not in liens                        # nouvelle actualité


def test_libelle_suivi() -> None:
    t = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
    assert libelle_suivi(None, t) is None
    assert libelle_suivi(t - timedelta(minutes=20), t) == "nouvelle"
    assert libelle_suivi(t - timedelta(hours=5), t) == "depuis 5 h"
    assert libelle_suivi(t - timedelta(hours=30), t) == "2e jour"


def _une() -> dict:
    t = datetime(2026, 12, 1, 13, 36, tzinfo=timezone.utc)
    return {"run_id": "cluster_x_v3.1.0", "execute_le": t, "version": "3.1.0", "nb_articles": 945,
            "actualites": [{
                "rang": 1, "titre": "Sarkozy <condamné> en appel", "nb_sources": 14, "nb_articles": 32,
                "mots_cles": ["sarkozy", "libyen"], "cohesion": 0.86, "confiance": "moyenne",
                "suivi": "nouvelle", "evolution": 3, "sources": ["Le Monde", "Libération"],
                "articles": [{"titre": "Titre A", "source": "Le Monde", "lien": "https://ex.fr/a?x=1&y=2",
                              "publie_le": t, "proximite": 0.9}],
                "debut": t, "fin": t}]}


def test_affichage_terminal() -> None:
    sortie = texte_terminal(_une(), nb_articles=1)
    assert " 1. Sarkozy <condamné> en appel" in sortie
    assert "14 sources · 32 articles · confiance moyenne · nouvelle · +3 articles" in sortie
    assert "→ Titre A (Le Monde)" in sortie


def test_page_html_echappe_les_titres() -> None:
    page = page_html(_une())
    assert "Sarkozy &lt;condamné&gt; en appel" in page
    assert 'href="https://ex.fr/a?x=1&amp;y=2"' in page
    assert "<title>La une du jour</title>" in page


def test_score_confiance_et_seuil_de_la_3_1_0() -> None:
    np = pytest.importorskip("numpy")
    from gazette.clustering import proba_meme_histoire, score_confiance

    cfg = {"a": 105.75, "b": -93.31}
    assert proba_meme_histoire(0.882, **cfg) == pytest.approx(0.5, abs=0.01)
    serres = np.array([[1.0, 0.0], [0.99, 0.141], [0.98, 0.199]], dtype=np.float32)
    serres /= np.linalg.norm(serres, axis=1, keepdims=True)
    lache = np.array([[1.0, 0.0], [0.8, 0.6]], dtype=np.float32)
    assert score_confiance(serres, cfg) > 0.95
    assert score_confiance(lache, cfg) < 0.05
    assert score_confiance(serres, None) is None


def test_confiance_moyenne_bloque_la_3_1_0_mais_pas_la_3_0_0() -> None:
    from pathlib import Path

    from gazette.evaluation import charger_config_evaluation, evaluer_metriques

    cfg = charger_config_evaluation(Path(__file__).parents[1] / "config" / "evaluation.yaml")
    v31 = {"algorithme": "actualites", "nb_articles": 961, "nb_themes": 20, "part_bruit": 0.75,
           "silhouette": 0.2, "plus_gros_theme": 0.033, "cohesion_min": 0.94,
           "confiance_moyenne": 0.85}
    assert evaluer_metriques(v31, cfg)["verdict"] == "accepte"
    r = evaluer_metriques({**v31, "confiance_moyenne": 0.5}, cfg)
    assert r["verdict"] == "recale" and "confiance_moyenne" in r["echecs"]
    v30 = {**v31, "confiance_moyenne": None, "cohesion_min": 0.83}
    r = evaluer_metriques(v30, cfg)
    assert r["verdict"] == "accepte"
    assert "confiance_moyenne" not in {s["nom"] for s in r["seuils"]}
