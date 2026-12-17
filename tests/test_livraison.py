"""Tests de la livraison (TD 7) : publier si tout passe, refuser avec une trace sinon."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from gazette.edition import (
    Article,
    Couverture,
    Edition,
    Theme,
    chemin_archive,
    chemin_brouillon,
    chemin_courant,
    construire_edition,
)
from gazette.livraison import chemin_rapport, livrer

CFG = {
    "fraicheur_heures": 24, "articles_min": 300, "sources_min": 12, "themes_min": 10,
    "articles_par_theme_min": 3, "articles_par_theme_max": 5, "heure_limite": "07:30",
}
PARIS = timezone(timedelta(hours=1), "Europe/Paris")
GENERE = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)  # 07:00 à Paris
JOUR = date(2026, 12, 7)


def horloge(*, minutes: int = 2):
    return lambda: GENERE + timedelta(minutes=minutes)


def edition_valide(genere_le: datetime = GENERE, run_id: str = "run_ok", **cov) -> Edition:
    themes = [
        Theme(i, f"Thème {i}", ("a",), 20, tuple(
            Article(f"T{i}{j}", f"https://s{j}.fr/{run_id}/{i}", f"s{j}", "PQN",
                    genere_le - timedelta(hours=2), 1.0)
            for j in range(4)
        ))
        for i in range(1, 13)
    ]
    base = {"nb_articles": 700, "nb_sources_pqn": 10, "nb_sources_pqr": 14, "fenetre_heures": 24,
            "genere_le": genere_le, "version_modele": "3.2.0", "run_id": run_id}
    jour = genere_le.astimezone(PARIS).date()
    return construire_edition(themes, Couverture(**{**base, **cov}), jour)


def edition_perimee() -> Edition:
    ed = edition_valide(run_id="run_perime")
    vieux = replace(ed.themes[0].articles[0], publie_le=GENERE - timedelta(hours=30))
    premier = replace(ed.themes[0], articles=(vieux, *ed.themes[0].articles[1:]))
    return replace(ed, themes=(premier, *ed.themes[1:]))


def test_edition_valide_publiee_avec_archive_et_url_stable(tmp_path) -> None:
    rapport = livrer(edition_valide, tmp_path, CFG, horloge(), fuseau=PARIS)
    assert rapport["statut"] == "publiee"
    assert rapport["refus"] == [] and rapport["nb_themes"] == 12
    archive = chemin_archive(tmp_path, JOUR)
    assert archive.read_text(encoding="utf-8") == chemin_courant(tmp_path).read_text(encoding="utf-8")
    assert "Édition du lundi 7 décembre 2026" in archive.read_text(encoding="utf-8")
    trace = json.loads(chemin_rapport(tmp_path, JOUR).read_text(encoding="utf-8"))
    assert trace["statut"] == "publiee" and len(trace["controles"]) == 8
    assert trace["publiee_le"] == (GENERE + timedelta(minutes=2)).isoformat()
    assert set(trace["durees"]) == {"generation", "controles", "publication"}
    assert trace["nb_articles_fenetre"] == 700 and trace["nb_sources"] == 24


def test_edition_refusee_n_est_pas_publiee_et_dit_pourquoi(tmp_path) -> None:
    rapport = livrer(edition_perimee, tmp_path, CFG, horloge(), fuseau=PARIS)
    assert rapport["statut"] == "refusee"
    assert rapport["publiee_le"] is None
    assert rapport["refus"] == ["fraicheur"]
    assert not chemin_archive(tmp_path, JOUR).exists()
    assert not chemin_courant(tmp_path).exists()
    assert chemin_brouillon(tmp_path, JOUR).exists()  # gardé pour comprendre
    trace = json.loads(chemin_rapport(tmp_path, JOUR).read_text(encoding="utf-8"))
    assert trace["statut"] == "refusee"
    echec = next(c for c in trace["controles"] if c["nom"] == "fraicheur")
    assert not echec["ok"] and "30.0 h" in echec["detail"]
    assert any(x.startswith("ÉCHEC") and "fraicheur" in x for x in rapport["texte"].splitlines())


def test_un_refus_laisse_en_ligne_l_edition_de_la_veille(tmp_path) -> None:
    hier = GENERE - timedelta(days=1)
    livrer(lambda: edition_valide(hier, "run_hier"), tmp_path, CFG,
           lambda: hier + timedelta(minutes=2), fuseau=PARIS)
    avant = chemin_courant(tmp_path).read_text(encoding="utf-8")
    assert "run_hier" in avant

    livrer(edition_perimee, tmp_path, CFG, horloge(), fuseau=PARIS)
    assert chemin_courant(tmp_path).read_text(encoding="utf-8") == avant


def test_sans_publier_l_edition_est_verifiee_pas_publiee(tmp_path) -> None:
    rapport = livrer(edition_valide, tmp_path, CFG, horloge(), publier_si_ok=False, fuseau=PARIS)
    assert rapport["statut"] == "verifiee"
    assert not chemin_archive(tmp_path, JOUR).exists()
    assert not chemin_courant(tmp_path).exists()


def test_une_execution_tardive_ne_remplace_pas_l_edition_de_7h(tmp_path) -> None:
    livrer(edition_valide, tmp_path, CFG, horloge(), fuseau=PARIS)
    avant = chemin_archive(tmp_path, JOUR).read_text(encoding="utf-8")
    rapport = livrer(lambda: edition_valide(run_id="run_tardif"), tmp_path, CFG, horloge(),
                     fuseau=PARIS)
    assert rapport["statut"] == "deja_publiee"
    assert chemin_archive(tmp_path, JOUR).read_text(encoding="utf-8") == avant


def test_generation_trop_tardive_refusee_sauf_execution_manuelle(tmp_path) -> None:
    tard = horloge(minutes=8 * 60)  # 15:00 à Paris
    refus = livrer(edition_valide, tmp_path, CFG, tard, fuseau=PARIS)
    assert refus["statut"] == "refusee" and refus["refus"] == ["heure_limite"]

    manuel = livrer(edition_valide, tmp_path, CFG, tard, ignorer={"heure_limite"}, fuseau=PARIS)
    assert manuel["statut"] == "publiee"
    assert manuel["ignores"] == ["heure_limite"]  # jamais silencieux
    trace = json.loads(chemin_rapport(tmp_path, JOUR).read_text(encoding="utf-8"))
    assert trace["ignores"] == ["heure_limite"]


def test_la_trace_d_une_publication_n_est_pas_ecrasee(tmp_path) -> None:
    livrer(edition_valide, tmp_path, CFG, horloge(), fuseau=PARIS)
    essai = livrer(edition_valide, tmp_path, CFG, horloge(minutes=8 * 60), fuseau=PARIS)
    assert essai["statut"] == "refusee"
    trace = json.loads(chemin_rapport(tmp_path, JOUR).read_text(encoding="utf-8"))
    assert trace["statut"] == "publiee"
    historique = (tmp_path / "controles" / "historique.jsonl").read_text(encoding="utf-8")
    assert [json.loads(x)["statut"] for x in historique.splitlines()] == ["publiee", "refusee"]


def test_la_publication_remplace_la_trace_d_un_refus(tmp_path) -> None:
    livrer(edition_perimee, tmp_path, CFG, horloge(), fuseau=PARIS)
    livrer(edition_valide, tmp_path, CFG, horloge(), fuseau=PARIS)
    trace = json.loads(chemin_rapport(tmp_path, JOUR).read_text(encoding="utf-8"))
    assert trace["statut"] == "publiee"
