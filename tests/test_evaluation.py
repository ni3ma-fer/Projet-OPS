"""Évaluation des règles : poids, précision, diagnostic, échantillonnage."""

from datetime import datetime, timezone

from gazette.evaluation import (
    GARDE,
    diagnostiquer,
    echantillonner,
    ecrire_annotations,
    lire_annotations,
    mesurer_poids,
    mesurer_precision,
    rendre_rapport,
    wilson,
)
from gazette.normalisation import normaliser_article

MAINTENANT = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)


def art(i, titre, source="Le Progrès", rubrique=None, h=8):
    return normaliser_article({
        "id": f"a{i}", "source": source, "titre": titre, "resume": "", "rubrique": rubrique,
        "lien": f"https://exemple.fr/{i}", "publie_le": f"2026-11-30T0{h}:00:00+00:00",
    })


CORPUS = [
    art(1, "Insolite. Une poutine dans l'espace", rubrique="Insolite"),  # R05 (rubrique + surtitre)
    art(2, "Quiz. Êtes-vous incollable ?", rubrique="Insolite"),       # R03 puis R05 : chevauchement
    art(3, "Le Sénat adopte la réforme des retraites"),
    art(4, "Le Sénat adopte la réforme des retraites", source="L'Alsace", h=9),  # R09
    art(5, "Axelle Red chute en plein concert", rubrique="People"),     # R05
]


def annotation(i, titre, decision, pollution, rubrique=""):
    return {"id": f"x{i}", "titre": titre, "lien": f"https://exemple.fr/{i}", "rubrique": rubrique,
            "publie_le": "2026-11-30T08:00:00+00:00", "decision": decision, "pollution": pollution,
            "source": "Test"}


def test_wilson():
    bas, haut = wilson(10, 10)
    assert 0.7 < bas < 0.75 and haut == 1.0  # 10/10 : on ne peut pas dire mieux que ~72 %
    assert wilson(0, 0) == (0.0, 1.0)
    bas, haut = wilson(90, 100)
    assert bas < 0.9 < haut


def test_poids_seule_effective_exclusive():
    poids = mesurer_poids(CORPUS, MAINTENANT)
    r03, r05 = poids["regles"]["R03_jeux"], poids["regles"]["R05_rubrique"]
    assert (r03["seule"], r03["effective"], r03["exclusive"]) == (1, 1, 0)  # le quiz est aussi Insolite
    assert (r05["seule"], r05["effective"], r05["exclusive"]) == (3, 2, 2)
    assert poids["regles"]["R09_doublon_exact"]["effective"] == 1
    assert poids["chevauchements"] == {("R03_jeux", "R05_rubrique"): 1}
    assert poids["regles"]["R05_rubrique"]["source_principale"] == "Le Progrès"


def test_precision_recalculee_avec_le_code_actuel():
    annotations = [
        annotation(1, "Quiz. Testez vos connaissances", "R03_jeux", "oui"),
        annotation(2, "Quiz. Le grand quiz de Noël", "R03_jeux", "oui"),
        annotation(3, "Un reportage au village", "R05_rubrique", "non", rubrique="Insolite"),
        annotation(4, "Black Friday : les meilleures offres", GARDE, "oui"),  # fuite
        annotation(5, "Le Sénat vote", GARDE, "non"),
        annotation(6, "Pas encore jugé", GARDE, ""),
    ]
    precision = mesurer_precision(annotations, MAINTENANT)
    assert precision["annotes"] == 5 and precision["a_annoter"] == 1
    assert precision["regles"]["R03_jeux"]["precision"] == 1.0
    assert precision["regles"]["R05_rubrique"]["precision"] == 0.0
    assert precision["regles"]["R05_rubrique"]["faux_exemples"] == ["Un reportage au village"]
    assert [f["titre"] for f in precision["fuites"]] == ["Black Friday : les meilleures offres"]
    assert precision["couverture"] == 2 / 3


def test_diagnostic():
    poids = {"seule": 20, "effective": 15, "exclusive": 10, "sources_lourdes": {}}
    assert "précision inconnue" in diagnostiquer(poids, {"annotes": 3})
    bonne = {"annotes": 20, "precision": 0.95, "faux": 1}
    assert diagnostiquer(poids, bonne) == "OK"
    mauvaise = {"annotes": 20, "precision": 0.7, "faux": 6}
    assert "TROP BLOQUANTE" in diagnostiquer(poids, mauvaise)
    lourde = {**poids, "sources_lourdes": {"Le Progrès": 0.4}}
    assert "pèse lourd sur Le Progrès 40%" in diagnostiquer(lourde, bonne)
    peu_mais_certain = {"annotes": 8, "precision": 0.25, "faux": 6, "intervalle": (0.07, 0.59)}
    assert "TROP BLOQUANTE" in diagnostiquer(poids, peu_mais_certain)
    assert "inactive" in diagnostiquer({**poids, "seule": 0, "effective": 0, "exclusive": 0}, None)


def test_echantillon_stratifie_reproductible_et_sans_doublon():
    tirage = echantillonner(CORPUS, set(), par_regle=5, gardes_n=5, maintenant=MAINTENANT)
    assert sorted(t["decision"] for t in tirage) == sorted(
        ["R03_jeux", "R05_rubrique", "R05_rubrique", "R09_doublon_exact", GARDE])
    assert tirage == echantillonner(CORPUS, set(), 5, 5, MAINTENANT)  # même graine, même tirage
    deja = {t["id"] for t in tirage}
    assert echantillonner(CORPUS, deja, 5, 5, MAINTENANT) == []


def test_annotations_aller_retour(tmp_path):
    chemin = tmp_path / "annotations.csv"
    lignes = [{"id": "a1", "titre": "Titre ; avec point-virgule", "pollution": "oui"}]
    ecrire_annotations(lignes, chemin)
    relu = lire_annotations(chemin)
    assert relu[0]["titre"] == "Titre ; avec point-virgule" and relu[0]["pollution"] == "oui"
    assert chemin.read_bytes().startswith(b"\xef\xbb\xbf")  # BOM : Excel lit les accents


def test_rapport_contient_le_tableau_et_les_sections():
    texte = rendre_rapport(mesurer_poids(CORPUS, MAINTENANT), mesurer_precision([], MAINTENANT),
                           "2026-11-30")
    assert "| `R05_rubrique` | 3 | 2 | 2 |" in texte
    for section in ("Faux positifs", "Fuites", "Chevauchements"):
        assert section in texte


def test_doublons_rejuges_avec_le_code_actuel():
    # annoté « non » alors que R10 l'avait écarté au tirage : si le code actuel le garde, ce
    # n'est plus un faux positif de R10 ; sans contexte (brut purgé), la décision du tirage reste
    a = annotation(1, "Rima Hassan condamnée par la justice ce lundi", "R10_doublon_approx", "non")
    a["id"] = "x1"
    sans_contexte = mesurer_precision([a], MAINTENANT)
    assert sans_contexte["regles"]["R10_doublon_approx"]["faux"] == 1
    avec_contexte = mesurer_precision([a], MAINTENANT, {"x1": None})
    assert avec_contexte["regles"]["R10_doublon_approx"]["annotes"] == 0
