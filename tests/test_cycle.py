"""Décision de promotion (gazette.cycle), sans base."""

from __future__ import annotations

import pytest

from gazette import cycle


@pytest.fixture
def decider(monkeypatch):
    """Lance evaluer_et_decider sur une candidate seule ; renvoie (bilan, versions recalées)."""

    def lancer(verdict: str, echecs: list[str]):
        recalees: list[str] = []
        monkeypatch.setattr(
            cycle, "evaluer_run",
            lambda conn, run_id, cfg: {"verdict": verdict, "echecs": echecs,
                                       "derive": {"alertes": []}},
        )
        monkeypatch.setattr(cycle.registre, "recaler",
                            lambda conn, version, *a, **k: recalees.append(version))
        monkeypatch.setattr(cycle, "publier_themes", lambda conn, run_id: 0)
        monkeypatch.setattr(cycle, "_verdict_precedent", lambda *a: verdict)
        runs = [{"role": "candidat", "version": "3.2.0", "run_id": "r1", "nb_themes": 0}]
        return cycle.evaluer_et_decider(None, runs, cfg_eval={"seuils": {}}), recalees

    return lancer


def test_base_vide_ne_condamne_pas_la_candidate(decider) -> None:
    bilan, recalees = decider("recale", ["nb_articles", "nb_themes_min", "silhouette"])
    assert recalees == []
    assert "reste candidate" in bilan["decisions"][0]


def test_mauvais_modele_reste_recale(decider) -> None:
    _, recalees = decider("recale", ["silhouette"])
    assert recalees == ["3.2.0"]
