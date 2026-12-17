"""Tests de l'édition du matin (TD 7) : choix des articles, rendu HTML, archive.

Fonctions pures et fichiers temporaires : pas de PostgreSQL, comme les tests du clustering.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from gazette.edition import (
    Article,
    Couverture,
    Edition,
    Theme,
    chemin_archive,
    chemin_brouillon,
    chemin_courant,
    choisir_articles,
    construire_edition,
    date_longue,
    ecrire_brouillon,
    lien_valide,
    nettoyer_lien,
    publier,
    rendre_html,
)

MAINTENANT = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
PARIS_HIVER = timezone(timedelta(hours=1), "Europe/Paris")


def article(source: str, n: int = 1, proba: float | None = 1.0, heures: int = 1, **kw) -> Article:
    return Article(
        titre=kw.get("titre", f"Titre {source} {n}"),
        lien=kw.get("lien", f"https://{source.lower().replace(' ', '')}.fr/article-{n}"),
        source=source,
        type_source=kw.get("type_source", "PQN"),
        publie_le=MAINTENANT - timedelta(hours=heures),
        probabilite=proba,
    )


def couverture() -> Couverture:
    return Couverture(
        nb_articles=600, nb_sources_pqn=9, nb_sources_pqr=13, fenetre_heures=24,
        genere_le=MAINTENANT, version_modele="3.2.0", run_id="cluster_test",
    )


def theme(rang: int, articles: list[Article], titre: str = "Un thème") -> Theme:
    return Theme(rang, titre, ("un", "deux"), len(articles), tuple(articles))


# ---- Liens ----
def test_nettoyer_lien_retire_le_suivi_et_garde_le_reste() -> None:
    assert nettoyer_lien("https://www.20minutes.fr/a?at_medium=display&at_campaign=149") == (
        "https://www.20minutes.fr/a"
    )
    assert nettoyer_lien("https://x.fr/a?id=7&utm_source=rss&utm_medium=flux") == "https://x.fr/a?id=7"
    assert nettoyer_lien("https://x.fr/a?fbclid=abc&page=2") == "https://x.fr/a?page=2"


def test_nettoyer_lien_sans_suivi_est_inchange() -> None:
    lien = "https://x.fr/a%20b?q=caf%C3%A9&page=2"
    assert nettoyer_lien(lien) == lien
    assert nettoyer_lien("https://x.fr/a") == "https://x.fr/a"


def test_lien_valide_refuse_javascript_et_liens_relatifs() -> None:
    assert lien_valide("https://www.lemonde.fr/a")
    assert lien_valide("http://x.fr/a")
    assert not lien_valide("javascript:alert(1)")
    assert not lien_valide("/article/3")
    assert not lien_valide("")


# ---- Choix des articles ----
def test_un_seul_article_par_source_le_mieux_classe_d_abord() -> None:
    candidats = [
        article("Le Monde", 1, proba=0.8),
        article("Le Monde", 2, proba=1.0),
        article("Midi Libre", 1, proba=0.9),
    ]
    choisis = choisir_articles(candidats)
    assert [(a.source, a.lien[-1]) for a in choisis] == [("Le Monde", "2"), ("Midi Libre", "1")]


def test_a_probabilite_egale_le_plus_recent_passe_en_premier() -> None:
    candidats = [article("A", heures=10), article("B", heures=1), article("C", heures=5)]
    assert [a.source for a in choisir_articles(candidats)] == ["B", "C", "A"]


def test_cinq_articles_au_plus() -> None:
    candidats = [article(f"Source {i}", heures=i) for i in range(1, 9)]
    assert len(choisir_articles(candidats)) == 5


def test_un_lien_deja_vu_est_ignore_et_un_lien_invalide_aussi() -> None:
    candidats = [
        article("A", lien="https://a.fr/1"),
        article("B", lien="javascript:alert(1)"),
        article("C", lien="https://c.fr/1"),
    ]
    choisis = choisir_articles(candidats, liens_vus={"https://a.fr/1"})
    assert [a.source for a in choisis] == ["C"]


def test_probabilite_absente_est_classee_derniere() -> None:
    candidats = [article("A", proba=None), article("B", proba=0.5)]
    assert [a.source for a in choisir_articles(candidats)] == ["B", "A"]


# ---- Construction de l'édition ----
def test_theme_trop_pauvre_est_ecarte_et_trace() -> None:
    riche = theme(1, [article("A"), article("B"), article("C")])
    pauvre = theme(2, [article("A", 2), article("A", 3), article("B", 2)])  # 2 sources seulement
    vide = theme(3, [])
    edition = construire_edition([riche, pauvre, vide], couverture(), date(2026, 12, 7))
    assert [t.rang for t in edition.themes] == [1]
    assert edition.themes_ecartes == (2, 3)


def test_un_lien_n_apparait_qu_une_fois_dans_l_edition() -> None:
    commun = article("A", lien="https://a.fr/commun")
    t1 = theme(1, [commun, article("B"), article("C"), article("D")])
    t2 = theme(2, [commun, article("E"), article("F"), article("G")])
    edition = construire_edition([t1, t2], couverture(), date(2026, 12, 7))
    liens = [a.lien for t in edition.themes for a in t.articles]
    assert len(liens) == len(set(liens))
    assert [t.rang for t in edition.themes] == [1, 2]  # t2 garde 3 articles sans le lien commun


def test_theme_ecarte_ne_consomme_pas_les_liens() -> None:
    pauvre = theme(1, [article("A", lien="https://a.fr/x"), article("B")])
    riche = theme(2, [article("A", lien="https://a.fr/x"), article("C"), article("D")])
    edition = construire_edition([pauvre, riche], couverture(), date(2026, 12, 7))
    assert edition.themes_ecartes == (1,)
    assert "https://a.fr/x" in [a.lien for a in edition.themes[0].articles]


def test_un_article_devenu_trop_vieux_depuis_le_regroupement_n_est_pas_affiche() -> None:
    # le run date de la demi-heure précédente : un article de sa fenêtre a pu passer 24 h
    perime = article("A", 9, heures=24.2)
    limite = article("B", 9, heures=24)
    frais = [article("C", 9, heures=23), article("D", 9, heures=3)]
    t = theme(1, [perime, limite, *frais])
    edition = construire_edition([t], couverture(), date(2026, 12, 7))
    sources = [a.source for a in edition.themes[0].articles]
    assert sorted(sources) == ["B", "C", "D"]  # A (24,2 h) écarté, B (24 h pile) gardé


def test_theme_dont_les_articles_sont_trop_vieux_est_ecarte() -> None:
    t = theme(1, [article("A", 1, heures=30), article("B", 1, heures=26), article("C", 1, heures=25)])
    edition = construire_edition([t], couverture(), date(2026, 12, 7))
    assert edition.themes == () and edition.themes_ecartes == (1,)


# ---- Rendu ----
def edition_exemple() -> Edition:
    t = theme(1, [
        article("Le Monde", titre="A & B <script>alert(1)</script>", lien="https://m.fr/a?x=1&y=2"),
        article("Midi Libre", type_source="PQR"),
        article("La Croix"),
    ], titre="Titre « du thème » & co")
    return construire_edition([t], couverture(), date(2026, 12, 7))


def test_date_longue_en_francais() -> None:
    assert date_longue(date(2026, 12, 7)) == "lundi 7 décembre 2026"
    assert date_longue(date(2027, 1, 1)) == "vendredi 1er janvier 2027"
    assert date_longue(date(2027, 2, 25)) == "jeudi 25 février 2027"


def test_rendu_contient_la_structure_du_contrat() -> None:
    page = rendre_html(edition_exemple(), PARIS_HIVER)
    assert '<meta name="gazette-schema" content="1.0">' in page
    assert 'data-date="2026-12-07"' in page
    assert 'data-run-id="cluster_test"' in page
    assert page.count('class="theme"') == 1
    assert page.count('class="article"') == 3
    assert 'data-type="PQR"' in page and 'data-type="PQN"' in page
    assert "Édition du lundi 7 décembre 2026" in page


def test_rendu_pied_de_page_couverture() -> None:
    page = rendre_html(edition_exemple(), PARIS_HIVER)
    assert "600 (fenêtre de 24 h)" in page
    assert "9 PQN, 13 PQR" in page
    assert "2026-12-07 07:00 (Europe/Paris)" in page  # 06:00 UTC = 07:00 à Paris en hiver
    assert "<dt>Version du modèle</dt><dd>3.2.0</dd>" in page


def test_rendu_echappe_tout_ce_qui_vient_des_flux() -> None:
    page = rendre_html(edition_exemple(), PARIS_HIVER)
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert 'href="https://m.fr/a?x=1&amp;y=2"' in page
    assert "Titre « du thème » &amp; co" in page


# ---- Brouillon, archive, URL stable ----
def test_brouillon_puis_publication_cree_archive_et_page_courante(tmp_path) -> None:
    jour = date(2026, 12, 7)
    ecrire_brouillon("<p>édition</p>", jour, tmp_path)
    assert chemin_brouillon(tmp_path, jour).read_text(encoding="utf-8") == "<p>édition</p>"
    assert not chemin_archive(tmp_path, jour).exists()  # pas publiée tant qu'on ne publie pas

    cible = publier(jour, tmp_path)
    assert cible == tmp_path / "2026-12-07.html"
    assert cible.read_text(encoding="utf-8") == "<p>édition</p>"
    assert chemin_courant(tmp_path).read_text(encoding="utf-8") == "<p>édition</p>"


def test_publier_sans_brouillon_echoue(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        publier(date(2026, 12, 7), tmp_path)


def test_une_edition_archivee_n_est_pas_ecrasee_sauf_force(tmp_path) -> None:
    jour = date(2026, 12, 7)
    ecrire_brouillon("v1", jour, tmp_path)
    publier(jour, tmp_path)
    ecrire_brouillon("v2", jour, tmp_path)
    with pytest.raises(FileExistsError):
        publier(jour, tmp_path)
    assert chemin_archive(tmp_path, jour).read_text(encoding="utf-8") == "v1"
    publier(jour, tmp_path, force=True)
    assert chemin_archive(tmp_path, jour).read_text(encoding="utf-8") == "v2"


def test_la_page_courante_suit_la_derniere_edition(tmp_path) -> None:
    hier, aujourdhui = date(2026, 12, 6), date(2026, 12, 7)
    for jour, texte in ((hier, "hier"), (aujourdhui, "aujourd'hui")):
        ecrire_brouillon(texte, jour, tmp_path)
        publier(jour, tmp_path)
    assert chemin_courant(tmp_path).read_text(encoding="utf-8") == "aujourd'hui"
    assert chemin_archive(tmp_path, hier).read_text(encoding="utf-8") == "hier"


def test_un_titre_identique_n_est_affiche_qu_une_fois() -> None:
    candidats = [
        article("A", titre="Le RN ne votera pas la censure", heures=1),
        article("B", titre="Le RN ne votera pas la censure", heures=2),
        article("C", heures=3),
    ]
    assert [a.source for a in choisir_articles(candidats)] == ["A", "C"]


def test_un_titre_deja_affiche_dans_un_autre_theme_est_ecarte() -> None:
    t1 = theme(1, [article("A", titre="Même dépêche"), article("B"), article("C")])
    t2 = theme(2, [article("D", titre="Même dépêche"), article("E"), article("F"), article("G")])
    edition = construire_edition([t1, t2], couverture(), date(2026, 12, 7))
    assert [a.source for a in edition.themes[1].articles] == ["E", "F", "G"]
