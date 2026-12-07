"""Titre lisible d'un theme : headline de l'article le plus central, sans prefixe parasite."""
from gazette.clustering import choisir_titre, nettoyer_titre


def test_nettoyer_titre_retire_lieu_et_direct():
    assert nettoyer_titre("Savoie. EN DIRECT - Un restaurant ferme ses portes") == "Un restaurant ferme ses portes"


def test_nettoyer_titre_retire_rubrique():
    assert nettoyer_titre("VIDÉO. Le gouvernement annonce un plan de relance") == "Le gouvernement annonce un plan de relance"


def test_choisir_titre_saute_les_directs():
    articles = [
        {"titre": "EN DIRECT - Législatives : suivez la soirée électorale en continu"},
        {"titre": "Législatives : la droite arrive en tête au premier tour"},
    ]
    assert choisir_titre(articles, [0, 1]) == "Législatives : la droite arrive en tête au premier tour"


def test_choisir_titre_prend_le_plus_central_quand_tout_est_correct():
    articles = [
        {"titre": "Teddy Riner annonce sa candidature à la présidentielle"},
        {"titre": "Riner candidat : les réactions du monde du sport"},
    ]
    assert choisir_titre(articles, [1, 0]) == "Riner candidat : les réactions du monde du sport"


def test_regrouper_donne_un_titre_lisible_a_chaque_theme():
    import pytest
    np = pytest.importorskip("numpy")

    from gazette.clustering import regrouper

    titres = [
        "Savoie. Un restaurant ferme après un contrôle sanitaire",
        "Un restaurant ferme après un contrôle sanitaire en Savoie",
        "Contrôle sanitaire : un restaurant fermé en urgence",
        "Le budget de l'État adopté à l'Assemblée nationale",
        "Assemblée : le budget de l'État est adopté de justesse",
        "Budget adopté : ce qui change pour les ménages en 2027",
    ]
    articles = [{"id": f"a{i}", "titre": t} for i, t in enumerate(titres)]
    vecteurs = np.vstack([np.tile([1.0, 0.0], (3, 1)), np.tile([0.0, 1.0], (3, 1))])

    def faux_clusterer(textes, matrice, cfg):
        return [0, 0, 0, 1, 1, 1], [1.0] * 6, {0: ["restaurant", "savoie"], 1: ["budget", "adopte"]}

    res = regrouper(articles, vecteurs, [a["id"] for a in articles], {}, faux_clusterer)
    assert all(t["titre"] and len(t["titre"]) >= 25 for t in res["themes"])
    assert not res["themes"][0]["titre"].startswith("Savoie.")   # prefixe de lieu retire
