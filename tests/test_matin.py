"""Tests de l'enchaînement de 7 h (TD 7) : regroupement récent ou non, métriques."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from gazette.matin import (
    derniere_publication,
    ecrire_metriques,
    format_prometheus,
    lire_rapport,
    metriques_du_matin,
    preparer_regroupement,
    regroupement_a_jour,
    resume_durees,
)

MAINTENANT = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)


# ---- Regroupement récent et accepté ? ----
@pytest.mark.parametrize("age_min, verdict, attendu", [
    (10, "accepte", True),
    (45, "accepte", True),      # pile à la limite
    (46, "accepte", False),     # trop vieux
    (10, "recale", False),      # l'évaluation l'a refusé
    (10, "revue", False),
    (10, None, False),          # jamais évalué
    (-5, "accepte", False),     # date dans le futur : horloge douteuse, on refait
])
def test_regroupement_a_jour(age_min: int, verdict: str | None, attendu: bool) -> None:
    execute_le = MAINTENANT - timedelta(minutes=age_min)
    assert regroupement_a_jour(execute_le, verdict, MAINTENANT) is attendu


def test_regroupement_inconnu_n_est_pas_a_jour() -> None:
    assert not regroupement_a_jour(None, "accepte", MAINTENANT)


def run(age_min: int, verdict: str | None = "accepte") -> dict:
    return {"run_id": f"run_{age_min}", "execute_le": MAINTENANT - timedelta(minutes=age_min),
            "verdict": verdict, "version_modele": "3.2.0", "nb_articles": 700}


class Cycle:
    """Faux cycle de regroupement : compte les appels."""

    def __init__(self) -> None:
        self.appels = 0

    def __call__(self, conn, maintenant):
        self.appels += 1
        return {"run_publie": "run_neuf", "decisions": ["rien à promouvoir"]}


def test_un_regroupement_recent_est_reutilise_sans_refaire_le_cycle() -> None:
    cycle = Cycle()
    bilan = preparer_regroupement(None, MAINTENANT, lire=lambda c: run(20), cycle=cycle)
    assert bilan["reutilise"] and bilan["run_id"] == "run_20" and bilan["age_min"] == 20
    assert cycle.appels == 0


@pytest.mark.parametrize("lecture, forcer", [
    (lambda c: run(90), False),           # trop vieux
    (lambda c: run(10, "recale"), False),  # refusé par l'évaluation
    (lambda c: None, False),              # aucun thème en base
    (lambda c: run(10), True),            # demandé explicitement
])
def test_le_cycle_est_refait_quand_le_regroupement_ne_convient_pas(lecture, forcer) -> None:
    cycle = Cycle()
    bilan = preparer_regroupement(None, MAINTENANT, forcer=forcer, lire=lecture, cycle=cycle)
    assert cycle.appels == 1 and not bilan["reutilise"]
    assert bilan["run_publie"] == "run_neuf" and bilan["decisions"] == ["rien à promouvoir"]


# ---- Métriques ----
RAPPORT = {
    "statut": "publiee", "date": "2026-12-07", "duree_s": 1.5,
    "termine_le": "2026-12-07T06:00:02+00:00",
    "durees": {"generation": 0.8, "controles": 0.1, "publication": 0.6},
    "nb_themes": 15, "themes_ecartes": [], "nb_articles_affiches": 75,
    "nb_articles_fenetre": 713, "nb_sources": 24,
    "controles": [{"nom": "fraicheur", "ok": True}, {"nom": "liens_uniques", "ok": False}],
}
REGROUPEMENT = {"duree_s": 12.4, "reutilise": False}


def valeurs(texte: str) -> dict[str, float]:
    sortie = {}
    for ligne in texte.splitlines():
        if ligne and not ligne.startswith("#"):
            cle, valeur = ligne.rsplit(" ", 1)
            sortie[cle] = float(valeur)
    return sortie


def test_metriques_durees_volumes_statut() -> None:
    v = valeurs(format_prometheus(RAPPORT, REGROUPEMENT, 1796623200.0))
    assert v['gazette_edition_duree_secondes{etape="regroupement"}'] == 12.4
    assert v['gazette_edition_duree_secondes{etape="generation"}'] == 0.8
    assert v['gazette_edition_duree_secondes{etape="total"}'] == 13.9
    assert v['gazette_edition_volume{type="articles_affiches"}'] == 75
    assert v['gazette_edition_volume{type="articles_fenetre"}'] == 713
    assert v['gazette_edition_volume{type="sources"}'] == 24
    assert v['gazette_edition_statut{statut="publiee"}'] == 1
    assert v['gazette_edition_statut{statut="refusee"}'] == 0
    assert v['gazette_edition_controle_ok{controle="fraicheur"}'] == 1
    assert v['gazette_edition_controle_ok{controle="liens_uniques"}'] == 0
    assert v["gazette_edition_derniere_publication_timestamp_seconds"] == 1796623200
    assert v["gazette_edition_regroupement_reutilise"] == 0


def test_metriques_sans_rapport_disent_erreur_sans_planter() -> None:
    v = valeurs(format_prometheus(None, None, None))
    assert v['gazette_edition_statut{statut="erreur"}'] == 1
    assert v['gazette_edition_statut{statut="publiee"}'] == 0
    assert "gazette_edition_derniere_publication_timestamp_seconds" not in v


def test_metriques_d_une_edition_refusee() -> None:
    refusee = {**RAPPORT, "statut": "refusee"}
    v = valeurs(format_prometheus(refusee, {"duree_s": 0.0, "reutilise": True}, None))
    assert v['gazette_edition_statut{statut="refusee"}'] == 1
    assert v["gazette_edition_regroupement_reutilise"] == 1


def test_ecriture_des_metriques_et_lecture_du_rapport(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("METRIQUES_DIR", str(tmp_path / "metriques"))
    dossier = tmp_path / "editions"
    (dossier / "controles").mkdir(parents=True)
    (dossier / "controles" / "2026-12-07.json").write_text(json.dumps(RAPPORT), encoding="utf-8")
    (dossier / "index.html").write_text("<p>x</p>", encoding="utf-8")

    assert lire_rapport(dossier, date(2026, 12, 7))["nb_themes"] == 15
    assert lire_rapport(dossier, date(2026, 12, 8)) is None
    assert derniere_publication(dossier) is not None
    assert derniere_publication(tmp_path / "vide") is None

    chemin = metriques_du_matin(REGROUPEMENT, dossier, date(2026, 12, 7))
    assert chemin == tmp_path / "metriques" / "edition.prom"
    assert 'gazette_edition_statut{statut="publiee"} 1' in chemin.read_text(encoding="utf-8")
    assert not (tmp_path / "metriques" / "edition.prom.tmp").exists()


def test_metriques_du_matin_sans_rapport_ecrivent_quand_meme(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("METRIQUES_DIR", str(tmp_path))
    chemin = metriques_du_matin(None, tmp_path / "editions", date(2026, 12, 7))
    assert 'gazette_edition_statut{statut="erreur"} 1' in chemin.read_text(encoding="utf-8")
    assert ecrire_metriques("x\n", tmp_path).read_text(encoding="utf-8") == "x\n"


def test_resume_des_durees_est_lisible() -> None:
    texte = resume_durees(RAPPORT, {"duree_s": 0.0, "reutilise": True})
    assert "regroupement évalué : 0.0 s (réutilisé)" in texte
    assert "total               : 1.5 s" in texte
