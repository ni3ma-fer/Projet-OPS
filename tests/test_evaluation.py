"""Évaluation automatique des runs (TD 6) : seuils, dérive, verdict, contrôle de version.

Logique pure, sans base : ces tests tournent dans la CI.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from gazette.clustering import regrouper
from gazette.evaluation import (
    alertes_derive,
    alertes_persistantes,
    charger_config_evaluation,
    contexte_derive,
    evaluer_metriques,
    lire_relecture,
    verifier_seuils,
    verifier_version,
)
from gazette.registre import empreinte

CFG = charger_config_evaluation(Path(__file__).parents[1] / "config" / "evaluation.yaml")

# Run de référence calibré sur le plafond de 15 thèmes maximum : il doit être accepté.
BON = {
    "nb_articles": 1075,
    "nb_themes": 12,
    "taille_mediane": 45.0,
    "part_bruit": 0.1367,
    "silhouette": 0.1871,
    "plus_gros_theme": 0.15,
}


def test_run_de_reference_accepte() -> None:
    r = evaluer_metriques(BON, CFG, mediane_nb_themes=12)
    assert r["verdict"] == "accepte"
    assert r["echecs"] == []
    assert r["derive"]["alertes"] == []


@pytest.mark.parametrize(
    ("modif", "echec"),
    [
        ({"part_bruit": 0.80}, "part_bruit"),  # « pas 80 % de bruit »
        ({"plus_gros_theme": 0.60}, "plus_gros_theme"),  # « pas un seul thème géant »
        ({"nb_themes": 1}, "nb_themes_min"),
        ({"nb_themes": 20}, "nb_themes_max"),  # dépasse le plafond de 15 thèmes
        ({"silhouette": -0.2}, "silhouette"),
        ({"nb_articles": 12}, "nb_articles"),
        ({"silhouette": None}, "silhouette"),  # métrique absente = échec
    ],
)
def test_garde_fous_recalent(modif: dict, echec: str) -> None:
    r = evaluer_metriques({**BON, **modif}, CFG)
    assert r["verdict"] == "recale"
    assert echec in r["echecs"]


def test_seuils_listent_valeur_et_attendu() -> None:
    lignes = verifier_seuils(BON, CFG["seuils"])
    assert {lg["nom"] for lg in lignes} >= {"part_bruit", "plus_gros_theme", "silhouette"}
    assert all(lg["ok"] for lg in lignes)


def test_alertes_derive() -> None:
    surv = CFG["derive"]["surveillance"]
    assert alertes_derive(BON, surv, 12) == []
    m = {**BON, "part_bruit": 0.25, "silhouette": 0.12, "nb_themes": 5}
    assert set(alertes_derive(m, surv, 12)) == {"part_bruit", "silhouette", "variation_nb_themes"}
    # sans historique, pas d'alerte de variation
    assert "variation_nb_themes" not in alertes_derive(m, surv, None)


def test_derive_persistante_deux_jours_de_suite() -> None:
    assert alertes_persistantes(["part_bruit"], [["part_bruit"]], 2) == ["part_bruit"]
    assert alertes_persistantes(["part_bruit"], [["silhouette"]], 2) == []
    assert alertes_persistantes(["part_bruit"], [], 2) == []  # pas de veille : pas de série
    assert alertes_persistantes(["part_bruit"], [["part_bruit"], []], 3) == []


def test_derive_persistante_donne_revue_pas_recale() -> None:
    m = {**BON, "part_bruit": 0.25}  # au-dessus de la surveillance, sous le seuil
    assert evaluer_metriques(m, CFG, 12, [[]])["verdict"] == "accepte"  # 1er jour
    r = evaluer_metriques(m, CFG, 12, [["part_bruit"]])  # 2e jour de suite
    assert r["verdict"] == "revue"
    assert r["derive"]["persistantes"] == ["part_bruit"]


def test_contexte_derive_jours_consecutifs() -> None:
    hist = [
        {
            "jour": date(2026, 12, 1),
            "nb_themes": 12,
            "verdict": "accepte",
            "evaluation": {"derive": {"alertes": ["part_bruit"]}},
        },
        {
            "jour": date(2026, 11, 30),
            "nb_themes": 10,
            "verdict": "accepte",
            "evaluation": {"derive": {"alertes": []}},
        },
        {
            "jour": date(2026, 11, 28),
            "nb_themes": 3,
            "verdict": "recale",
            "evaluation": {"derive": {"alertes": ["silhouette"]}},
        },
    ]
    mediane, consecutifs = contexte_derive(hist, date(2026, 12, 2))
    assert mediane == 11.0  # le run recalé n'entre pas dans la médiane
    assert consecutifs == [["part_bruit"], []]  # le 29/11 manque : la série s'arrête au 30/11


def test_version_doit_changer_avec_les_parametres() -> None:
    base = {"version": "1.0.0", "hdbscan": {"min_cluster_size": 4}}
    assert verifier_version(base, base) is None
    assert verifier_version({**base, "version": "1.1.0"}, base) is None
    erreur = verifier_version({**base, "hdbscan": {"min_cluster_size": 6}}, base)
    assert erreur and "incrémentez" in erreur
    assert (
        verifier_version({**base, "hdbscan": {"min_cluster_size": 6}, "version": "1.1.0"}, base)
        is None
    )


def test_empreinte_ignore_le_numero_de_version() -> None:
    a = {"version": "1.0.0", "umap": {"n_neighbors": 10}}
    assert empreinte(a) == empreinte({**a, "version": "2.0.0"})
    assert empreinte(a) != empreinte({**a, "umap": {"n_neighbors": 15}})


def test_regrouper_sans_base_donne_affectations_et_plus_gros_theme() -> None:
    np = pytest.importorskip("numpy")
    articles = [{"id": f"a{i}"} for i in range(10)]
    vecteurs = np.vstack([np.ones((6, 4)), -np.ones((3, 4)), np.zeros((1, 4)) + 0.1])

    def faux_clusterer(textes, matrice, cfg):
        labels = [0] * 6 + [1] * 3 + [-1]
        return labels, [1.0] * 10, {0: ["sarkozy", "prison"], 1: ["noel", "marche"]}

    res = regrouper(articles, vecteurs, [a["id"] for a in articles], {}, faux_clusterer)
    assert res["metriques"]["plus_gros_theme"] == 0.6
    assert [t["nom"] for t in res["themes"]] == ["sarkozy / prison", "noel / marche"]
    assert len(res["affectations"]) == 9  # le bruit n'est affecté à rien


def test_lire_relecture(tmp_path: Path) -> None:
    f = tmp_path / "r.csv"
    f.write_text(
        "run_id;article_id;source;titre;theme;bien_place;commentaire\n"
        "r1;a1;Libé;Titre;t;oui;\nr1;a2;Libé;Titre;t;Non;intrus\n",
        encoding="utf-8-sig",
    )
    lignes = lire_relecture(f)
    assert [lg["bien_place"] for lg in lignes] == [True, False]
    f.write_text(
        "run_id;article_id;source;titre;theme;bien_place;commentaire\n"
        "r1;a1;Libé;Titre;t;;\n",
        encoding="utf-8-sig",
    )
    with pytest.raises(ValueError):
        lire_relecture(f)