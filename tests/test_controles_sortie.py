"""Tests des contrôles en sortie (TD 7) : chaque contrôle est testé avec une édition
fabriquée pour être refusée, puis avec une édition valide qui doit passer."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from gazette.controles_sortie import (
    bloquants,
    charger_config,
    resume,
    verifier,
)
from gazette.edition import (
    Article,
    Couverture,
    Edition,
    Theme,
    construire_edition,
    rendre_html,
)

CFG = {
    "fraicheur_heures": 24, "articles_min": 300, "sources_min": 12, "themes_min": 10,
    "articles_par_theme_min": 3, "articles_par_theme_max": 5, "heure_limite": "07:30",
}
PARIS = timezone(timedelta(hours=1), "Europe/Paris")
GENERE = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)  # 07:00 à Paris
FIN_A_L_HEURE = GENERE + timedelta(minutes=2)


def article(source: str, n: int, heures: float = 2.0) -> Article:
    return Article(
        titre=f"Titre {n}", lien=f"https://{source}.fr/{n}", source=source,
        type_source="PQN", publie_le=GENERE - timedelta(hours=heures), probabilite=1.0,
    )


def couverture(**kw) -> Couverture:
    base = {"nb_articles": 700, "nb_sources_pqn": 10, "nb_sources_pqr": 14, "fenetre_heures": 24,
            "genere_le": GENERE, "version_modele": "3.2.0", "run_id": "run_test"}
    return Couverture(**{**base, **kw})


def themes_valides(nb: int = 12) -> list[Theme]:
    return [
        Theme(i, f"Thème {i}", ("a", "b"), 20,
              tuple(article(f"s{j}", i * 10 + j) for j in range(4)))
        for i in range(1, nb + 1)
    ]


def edition(themes: list[Theme] | None = None, **cov) -> Edition:
    return construire_edition(themes or themes_valides(), couverture(**cov), date(2026, 12, 7))


def lancer(ed: Edition, page: str | None = None, fin: datetime = FIN_A_L_HEURE, ignorer=()):
    page = page if page is not None else rendre_html(ed, PARIS)
    return {r.nom: r for r in verifier(ed, page, CFG, fin, ignorer, PARIS)}


# ---- L'édition valide passe tout ----
def test_une_edition_valide_passe_tous_les_controles() -> None:
    resultats = lancer(edition())
    assert [n for n, r in resultats.items() if not r.ok] == []
    assert list(resultats) == [
        "fraicheur", "themes_non_vides", "liens_uniques", "articles_suffisants",
        "sources_suffisantes", "themes_suffisants", "heure_limite", "page_conforme",
    ]


# ---- Chaque contrôle refuse l'édition fabriquée pour lui ----
def test_fraicheur_refuse_un_article_de_plus_de_24_h() -> None:
    # fabriqué après construction : le générateur filtre déjà les articles trop vieux
    ed = edition()
    vieux = replace(ed.themes[0].articles[0], publie_le=GENERE - timedelta(hours=25))
    premier = replace(ed.themes[0], articles=(vieux, *ed.themes[0].articles[1:]))
    r = lancer(replace(ed, themes=(premier, *ed.themes[1:])))["fraicheur"]
    assert not r.ok and r.valeur == 25.0
    assert "1 article(s) de plus de 24 h" in r.detail


def test_fraicheur_accepte_exactement_24_h() -> None:
    themes = themes_valides()
    limite = replace(themes[0].articles[0], publie_le=GENERE - timedelta(hours=24))
    themes[0] = replace(themes[0], articles=(limite, *themes[0].articles[1:]))
    assert lancer(edition(themes))["fraicheur"].ok


@pytest.mark.parametrize("nb_articles", [0, 2, 6])
def test_themes_non_vides_refuse_un_theme_hors_de_3_a_5_articles(nb_articles: int) -> None:
    # construire_edition écarterait ce thème : on fabrique l'édition à la main
    ed = edition()
    fautif = replace(
        ed.themes[0], articles=tuple(article(f"z{k}", 900 + k) for k in range(nb_articles))
    )
    ed = replace(ed, themes=(fautif, *ed.themes[1:]))
    r = lancer(ed, page="")["themes_non_vides"]
    assert not r.ok and f"thème 1 : {nb_articles} article(s)" in r.detail


def test_liens_uniques_refuse_un_lien_affiche_deux_fois() -> None:
    ed = edition()
    copie = ed.themes[0].articles[0]
    autre = replace(ed.themes[1], articles=(copie, *ed.themes[1].articles[1:]))
    ed = replace(ed, themes=(ed.themes[0], autre, *ed.themes[2:]))
    r = lancer(ed, page="")["liens_uniques"]
    assert not r.ok and r.valeur == 1 and copie.lien in r.detail


@pytest.mark.parametrize("nom, champ, valeur", [
    ("articles_suffisants", "nb_articles", 299),
    ("sources_suffisantes", "nb_sources_pqr", 1),  # 10 PQN + 1 PQR = 11 < 12
])
def test_volumes_trop_faibles_sont_refuses(nom: str, champ: str, valeur: int) -> None:
    assert not lancer(edition(**{champ: valeur}))[nom].ok


def test_volumes_au_seuil_sont_acceptes() -> None:
    r = lancer(edition(nb_articles=300, nb_sources_pqn=6, nb_sources_pqr=6))
    assert r["articles_suffisants"].ok and r["sources_suffisantes"].ok


def test_themes_suffisants_refuse_moins_de_10_themes() -> None:
    r = lancer(edition(themes_valides(9)))["themes_suffisants"]
    assert not r.ok and r.valeur == 9
    assert lancer(edition(themes_valides(10)))["themes_suffisants"].ok


def test_heure_limite_refuse_une_generation_apres_7h30() -> None:
    en_retard = datetime(2026, 12, 7, 6, 31, tzinfo=timezone.utc)  # 07:31 à Paris
    r = lancer(edition(), fin=en_retard)["heure_limite"]
    assert not r.ok and r.valeur == "07:31"
    assert lancer(edition(), fin=datetime(2026, 12, 7, 6, 30, tzinfo=timezone.utc))[
        "heure_limite"].ok


def test_heure_limite_refuse_une_edition_terminee_le_lendemain() -> None:
    lendemain = datetime(2026, 12, 8, 5, 0, tzinfo=timezone.utc)  # 06:00 le 8, mais pour le 7
    assert not lancer(edition(), fin=lendemain)["heure_limite"].ok


def test_page_conforme_refuse_une_page_abimee() -> None:
    ed = edition()
    page = rendre_html(ed, PARIS)
    sans_schema = page.replace('<meta name="gazette-schema" content="1.0">', "")
    assert not lancer(ed, page=sans_schema)["page_conforme"].ok

    une_section_en_moins = page.replace('<section class="theme"', "<div", 1)
    r = lancer(ed, page=une_section_en_moins)["page_conforme"]
    assert not r.ok and "section(s)" in r.detail

    assert not lancer(ed, page="<html></html>")["page_conforme"].ok
    sans_pied = page.replace("<dt>Run</dt>", "")
    assert not lancer(ed, page=sans_pied)["page_conforme"].ok


def test_page_conforme_refuse_un_article_perdu_au_rendu() -> None:
    ed = edition()
    page = rendre_html(ed, PARIS).replace('<li class="article">', "<li>", 1)
    r = lancer(ed, page=page)["page_conforme"]
    assert not r.ok and "attendu" in r.detail


# ---- Bloquant, ignoré, lisible ----
def test_un_echec_ignore_ne_bloque_pas_mais_reste_trace() -> None:
    tard = datetime(2026, 12, 7, 13, 0, tzinfo=timezone.utc)
    ed = edition()
    resultats = verifier(ed, rendre_html(ed, PARIS), CFG, tard, ignorer={"heure_limite"}, fuseau=PARIS)
    heure = next(r for r in resultats if r.nom == "heure_limite")
    assert not heure.ok and heure.ignore
    assert bloquants(resultats) == []
    assert "IGNORÉ" in resume(resultats)


def test_ignorer_ne_masque_pas_un_autre_echec() -> None:
    ed = edition(nb_articles=10)
    resultats = verifier(ed, rendre_html(ed, PARIS), CFG, FIN_A_L_HEURE,
                         ignorer={"heure_limite"}, fuseau=PARIS)
    assert [r.nom for r in bloquants(resultats)] == ["articles_suffisants"]


def test_ignorer_un_controle_qui_passe_ne_le_marque_pas_ignore() -> None:
    ed = edition()
    resultats = verifier(ed, rendre_html(ed, PARIS), CFG, FIN_A_L_HEURE,
                         ignorer={"heure_limite"}, fuseau=PARIS)
    assert not any(r.ignore for r in resultats)


def test_resume_lisible() -> None:
    texte = resume(lancer(edition(nb_articles=10)).values())
    lignes = texte.splitlines()
    assert any(x.startswith("ÉCHEC") and "articles_suffisants" in x for x in lignes)
    assert any(x.startswith("OK") and "fraicheur" in x for x in lignes)


# ---- Configuration ----
def test_charger_config_lit_les_seuils(tmp_path) -> None:
    fichier = tmp_path / "edition.yaml"
    fichier.write_text("controles:\n  articles_min: 42\n  heure_limite: '07:15'\n", encoding="utf-8")
    cfg = charger_config(fichier)
    assert cfg["articles_min"] == 42 and cfg["heure_limite"] == "07:15"


def test_config_du_depot_contient_tous_les_seuils() -> None:
    cfg = charger_config("config/edition.yaml")
    assert set(cfg) == set(CFG)
