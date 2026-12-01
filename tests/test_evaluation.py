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

# Run de référence du 30/11 (docs/mlops.md) : il doit être accepté.
BON = {"nb_articles": 1075, "nb_themes": 89, "taille_mediane": 7.0, "part_bruit": 0.1367,
       "silhouette": 0.1871, "plus_gros_theme": 0.068}


def test_run_de_reference_accepte() -> None:
    r = evaluer_metriques(BON, CFG, mediane_nb_themes=92)
    assert r["verdict"] == "accepte"
    assert r["echecs"] == []
    assert r["derive"]["alertes"] == []


@pytest.mark.parametrize(
    ("modif", "echec"),
    [
        ({"part_bruit": 0.80}, "part_bruit"),             # « pas 80 % de bruit »
        ({"plus_gros_theme": 0.60}, "plus_gros_theme"),   # « pas un seul thème géant »
        ({"nb_themes": 1}, "nb_themes_min"),
        ({"nb_themes": 900}, "nb_themes_max"),
        ({"silhouette": -0.2}, "silhouette"),
        ({"nb_articles": 12}, "nb_articles"),
        ({"silhouette": None}, "silhouette"),             # métrique absente = échec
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
    assert alertes_derive(BON, surv, 90) == []
    m = {**BON, "part_bruit": 0.25, "silhouette": 0.12, "nb_themes": 30}
    assert set(alertes_derive(m, surv, 90)) == {"part_bruit", "silhouette", "variation_nb_themes"}
    # sans historique, pas d'alerte de variation
    assert "variation_nb_themes" not in alertes_derive(m, surv, None)


def test_derive_persistante_deux_jours_de_suite() -> None:
    assert alertes_persistantes(["part_bruit"], [["part_bruit"]], 2) == ["part_bruit"]
    assert alertes_persistantes(["part_bruit"], [["silhouette"]], 2) == []
    assert alertes_persistantes(["part_bruit"], [], 2) == []        # pas de veille : pas de série
    assert alertes_persistantes(["part_bruit"], [["part_bruit"], []], 3) == []


def test_derive_persistante_donne_revue_pas_recale() -> None:
    m = {**BON, "part_bruit": 0.25}                       # au-dessus de la surveillance, sous le seuil
    assert evaluer_metriques(m, CFG, 90, [[]])["verdict"] == "accepte"           # 1er jour
    r = evaluer_metriques(m, CFG, 90, [["part_bruit"]])                          # 2e jour de suite
    assert r["verdict"] == "revue"
    assert r["derive"]["persistantes"] == ["part_bruit"]


def test_contexte_derive_jours_consecutifs() -> None:
    hist = [
        {"jour": date(2026, 12, 1), "nb_themes": 90, "verdict": "accepte",
         "evaluation": {"derive": {"alertes": ["part_bruit"]}}},
        {"jour": date(2026, 11, 30), "nb_themes": 80, "verdict": "accepte",
         "evaluation": {"derive": {"alertes": []}}},
        {"jour": date(2026, 11, 28), "nb_themes": 5, "verdict": "recale",
         "evaluation": {"derive": {"alertes": ["silhouette"]}}},
    ]
    mediane, consecutifs = contexte_derive(hist, date(2026, 12, 2))
    assert mediane == 85.0                      # le run recalé n'entre pas dans la médiane
    assert consecutifs == [["part_bruit"], []]  # le 29/11 manque : la série s'arrête au 30/11


def test_version_doit_changer_avec_les_parametres() -> None:
    base = {"version": "1.0.0", "hdbscan": {"min_cluster_size": 4}}
    assert verifier_version(base, base) is None
    assert verifier_version({**base, "version": "1.1.0"}, base) is None
    erreur = verifier_version({**base, "hdbscan": {"min_cluster_size": 6}}, base)
    assert erreur and "incrémentez" in erreur
    assert verifier_version({**base, "hdbscan": {"min_cluster_size": 6}, "version": "1.1.0"},
                            base) is None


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
    assert len(res["affectations"]) == 9                     # le bruit n'est affecté à rien


def test_lire_relecture(tmp_path: Path) -> None:
    f = tmp_path / "r.csv"
    f.write_text("run_id;article_id;source;titre;theme;bien_place;commentaire\n"
                 "r1;a1;Libé;Titre;t;oui;\nr1;a2;Libé;Titre;t;Non;intrus\n", encoding="utf-8-sig")
    lignes = lire_relecture(f)
    assert [lg["bien_place"] for lg in lignes] == [True, False]
    f.write_text("run_id;article_id;source;titre;theme;bien_place;commentaire\n"
                 "r1;a1;Libé;Titre;t;;\n", encoding="utf-8-sig")
    with pytest.raises(ValueError):
        lire_relecture(f)


# --- grands thèmes (version 2.0.0) ----------------------------------------------------------

BON_V2 = {**BON, "nb_grands_themes": 14, "plus_gros_grand_theme": 0.128, "part_divers": 0.032}


def test_v2_grands_themes_acceptes() -> None:
    r = evaluer_metriques(BON_V2, CFG, mediane_nb_themes=90)
    assert r["verdict"] == "accepte"
    assert "nb_grands_themes_min" in {s["nom"] for s in r["seuils"]}


@pytest.mark.parametrize(
    ("modif", "echec"),
    [
        ({"nb_grands_themes": 3}, "nb_grands_themes_min"),
        ({"nb_grands_themes": 40}, "nb_grands_themes_max"),
        ({"plus_gros_grand_theme": 0.6}, "plus_gros_grand_theme"),
        ({"part_divers": 0.5}, "part_divers"),
    ],
)
def test_v2_garde_fous_grands_themes(modif: dict, echec: str) -> None:
    r = evaluer_metriques({**BON_V2, **modif}, CFG)
    assert r["verdict"] == "recale"
    assert echec in r["echecs"]


def test_v1_sans_grands_themes_reste_evaluable() -> None:
    # un retour arrière vers 1.x ne doit pas être recalé faute de grands thèmes
    r = evaluer_metriques(BON, CFG)
    assert r["verdict"] == "accepte"
    assert "part_divers" not in {s["nom"] for s in r["seuils"]}


def test_metriques_grands_themes() -> None:
    from gazette.evaluation import metriques_grands_themes

    themes = [
        {"grand_theme": "Sport", "taille": 30},
        {"grand_theme": "Sport", "taille": 10},
        {"grand_theme": "Politique", "taille": 50},
        {"grand_theme": "Divers", "taille": 10},
    ]
    m = metriques_grands_themes(themes)
    assert m == {"nb_grands_themes": 3, "plus_gros_grand_theme": 0.5, "part_divers": 0.1}
    assert metriques_grands_themes([{"taille": 5}]) == {}            # run v1.x


def test_attribuer_grands_themes_et_divers() -> None:
    np = pytest.importorskip("numpy")
    from gazette.clustering import attribuer_grands_themes

    protos = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    centres = {0: [0.9, 0.1, 0.0], 1: [0.1, 0.8, 0.1], 2: [0.0, 0.1, 1.0]}
    r = attribuer_grands_themes(centres, ["Sport", "Politique"], protos, 0.3, "Divers")
    assert r[0][0] == "Sport"
    assert r[1][0] == "Politique"
    assert r[2][0] == "Divers"          # loin des deux prototypes
    assert r[2][1] < 0.3


def test_regrouper_range_les_sujets_dans_les_grands_themes() -> None:
    np = pytest.importorskip("numpy")
    articles = [{"id": f"a{i}"} for i in range(9)]
    vecteurs = np.vstack([np.tile([1.0, 0.0], (5, 1)), np.tile([0.0, 1.0], (4, 1))])

    def faux_clusterer(textes, matrice, cfg):
        return [0] * 5 + [1] * 4, [1.0] * 9, {0: ["coupe", "france"], 1: ["budget", "vote"]}

    def faux_encodeur(phrases):
        return [[1.0, 0.0] if "match" in p else [0.0, 1.0] for p in phrases]

    cfg = {"grands_themes": {"seuil_divers": 0.3, "nom_divers": "Divers", "liste": [
        {"nom": "Sport", "exemples": ["un match"]},
        {"nom": "Politique", "exemples": ["le budget"]},
    ]}}
    res = regrouper(articles, vecteurs, [a["id"] for a in articles], cfg, faux_clusterer,
                    faux_encodeur)
    assert [t["grand_theme"] for t in res["themes"]] == ["Sport", "Politique"]
    assert res["metriques"]["nb_grands_themes"] == 2
    assert res["metriques"]["part_divers"] == 0.0


# --- actualités du jour (version 3.0.0) -------------------------------------------------------

BON_V3 = {"algorithme": "actualites", "nb_articles": 942, "nb_themes": 20, "taille_mediane": 9.0,
          "part_bruit": 0.755, "silhouette": 0.30, "plus_gros_theme": 0.036, "cohesion_min": 0.83}


def test_v3_actualites_acceptees_malgre_le_bruit() -> None:
    # 75 % des articles hors des actualités : voulu, ce n'est pas un échec
    r = evaluer_metriques(BON_V3, CFG, mediane_nb_themes=19)
    assert r["verdict"] == "accepte"
    assert "part_bruit" not in {s["nom"] for s in r["seuils"]}
    assert "cohesion_min" in {s["nom"] for s in r["seuils"]}


@pytest.mark.parametrize(
    ("modif", "echec"),
    [
        ({"nb_themes": 6}, "nb_themes_min"),            # moins de 10 actualités
        ({"nb_themes": 35}, "nb_themes_max"),           # plus de 20
        ({"cohesion_min": 0.6}, "cohesion_min"),        # une actualité mélange des histoires
        ({"plus_gros_theme": 0.3}, "plus_gros_theme"),
    ],
)
def test_v3_garde_fous_actualites(modif: dict, echec: str) -> None:
    r = evaluer_metriques({**BON_V3, **modif}, CFG)
    assert r["verdict"] == "recale"
    assert echec in r["echecs"]


def _jeu_trois_histoires(np):
    """3 histoires (4 articles, 3 sources chacune) + 1 histoire d'une seule source + 3 isolés."""
    rng = np.random.default_rng(0)
    axes = np.eye(8)
    vecs, articles = [], []
    for h, nb in ((0, 6), (1, 5), (2, 4)):
        for k in range(nb):
            vecs.append(axes[h] + 0.05 * rng.standard_normal(8))
            articles.append({"id": f"h{h}_{k}", "source": f"src{k % 3}", "titre": f"Histoire {h} n°{k}"})
    for k in range(4):                                   # bien groupée, mais une seule source
        vecs.append(axes[3] + 0.05 * rng.standard_normal(8))
        articles.append({"id": f"solo_{k}", "source": "src0", "titre": "Sujet maison"})
    for k in range(3):
        vecs.append(axes[4 + k])
        articles.append({"id": f"isole_{k}", "source": "src1", "titre": "Isolé"})
    return articles, np.asarray(vecs, dtype=np.float32)


def test_regrouper_actualites_classe_par_sources_puis_taille() -> None:
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    articles, vecteurs = _jeu_trois_histoires(np)
    cfg = {"algorithme": "actualites",
           "actualites": {"seuil_distance": 0.4, "min_articles": 3, "min_sources": 3, "nb_max": 20},
           "vectorizer": {"top_n_words": 3}}
    res = regrouper(articles, vecteurs, [a["titre"] for a in articles], cfg)
    themes = res["themes"]
    assert [t["taille"] for t in themes] == [6, 5, 4]          # « Sujet maison » exclu
    assert [t["topic_num"] for t in themes] == [1, 2, 3]
    assert all(t["nb_sources"] == 3 for t in themes)
    assert themes[0]["nom"].startswith("Histoire 0")           # titre de l'article central
    assert res["metriques"]["nb_themes"] == 3
    assert res["metriques"]["cohesion_min"] > 0.9
    assert {a["article_id"] for a in res["affectations"]}.isdisjoint({"solo_0", "isole_0"})


def test_regrouper_actualites_garde_les_plus_reprises() -> None:
    np = pytest.importorskip("numpy")
    pytest.importorskip("sklearn")
    articles, vecteurs = _jeu_trois_histoires(np)
    cfg = {"algorithme": "actualites",
           "actualites": {"seuil_distance": 0.4, "min_articles": 3, "min_sources": 3, "nb_max": 2},
           "vectorizer": {}}
    res = regrouper(articles, vecteurs, [a["id"] for a in articles], cfg)
    assert [t["taille"] for t in res["themes"]] == [6, 5]


def test_config_v3_actualites() -> None:
    from gazette.clustering import charger_config

    cfg = charger_config(Path(__file__).parents[1] / "config" / "clustering.yaml")
    assert cfg["algorithme"] == "actualites"
    assert 10 <= cfg["actualites"]["nb_max"] <= 20
    assert cfg["actualites"]["min_sources"] >= 2
