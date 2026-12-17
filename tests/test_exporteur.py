"""Tests de l'endpoint /metrics (TD 8) : sans base ni réseau."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from gazette.exporteur import (
    Metriques,
    conformite_brut,
    page,
    publication,
    slo_publication,
)

APRES_7H30 = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
AVANT_7H30 = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)


def base_coupee():
    raise OSError("connexion refusée")


def test_format_prometheus_et_echappement() -> None:
    m = Metriques()
    m.ajouter("x", "aide", 1, source='Le "Monde"')
    m.ajouter("x", "aide", 0.5, source="B")
    m.ajouter("y", "aide", None)
    assert m.texte() == (
        '# HELP x aide\n# TYPE x gauge\nx{source="Le \\"Monde\\""} 1\nx{source="B"} 0.5\n'
    )


def test_base_coupee_la_page_est_servie_quand_meme(tmp_path) -> None:
    texte = page(tmp_path, APRES_7H30, base_coupee, base_coupee)
    assert "gazette_base_up 0" in texte
    assert "gazette_airflow_base_up 0" in texte
    assert "gazette_publication_en_retard 1" in texte


def test_pas_en_retard_avant_7h30(tmp_path) -> None:
    m = Metriques()
    publication(m, tmp_path, AVANT_7H30)
    assert "gazette_publication_en_retard 0" in m.texte()


def test_edition_du_jour_publiee(tmp_path) -> None:
    (tmp_path / "controles").mkdir()
    (tmp_path / "2026-12-10.html").write_text("x", encoding="utf-8")
    (tmp_path / "controles" / "2026-12-10.json").write_text(
        json.dumps({"statut": "publiee", "controles": [{"nom": "fraicheur", "valeur": 22.8}]}),
        encoding="utf-8")
    m = Metriques()
    publication(m, tmp_path, APRES_7H30)
    texte = m.texte()
    assert "gazette_publication_aujourdhui 1" in texte
    assert "gazette_publication_en_retard 0" in texte
    assert "gazette_publication_age_max_article_heures 22.8" in texte


def test_bruts_au_dela_de_la_retention(tmp_path) -> None:
    for jour in ("2026-12-01", "2026-12-10"):
        (tmp_path / f"dt={jour}").mkdir()
        (tmp_path / f"dt={jour}" / "a.jsonl").write_text("{}\n{}\n", encoding="utf-8")
    m = Metriques()
    conformite_brut(m, tmp_path, APRES_7H30)
    assert "gazette_conformite_bruts_hors_retention 2" in m.texte()


def test_les_fichiers_prom_sont_repris(tmp_path) -> None:
    (tmp_path / "metriques").mkdir()
    (tmp_path / "metriques" / "qualite.prom").write_text("gazette_qualite_x 1\n", encoding="utf-8")
    assert "gazette_qualite_x 1" in page(tmp_path, APRES_7H30, base_coupee, base_coupee)


def test_fichier_illisible_la_page_est_servie_quand_meme(tmp_path) -> None:
    editions = tmp_path / "editions"
    (editions / "controles").mkdir(parents=True)
    (editions / "2026-12-10.html").write_text("x", encoding="utf-8")
    (editions / "controles" / "2026-12-10.json").write_text("{tronqué", encoding="utf-8")
    texte = page(tmp_path, APRES_7H30, base_coupee, base_coupee)
    assert "gazette_fichiers_up 0" in texte
    assert "gazette_publication_aujourdhui 1" in texte


def test_slo_publication_avant_7h30(tmp_path) -> None:
    for jour, heure in (("2026-12-09", 6), ("2026-12-10", 12)):  # 7 h et 13 h à Paris
        archive = tmp_path / f"{jour}.html"
        archive.write_text("x", encoding="utf-8")
        publie = datetime.fromisoformat(f"{jour}T{heure:02d}:00:00+00:00").timestamp()
        os.utime(archive, (publie, publie))
    m = Metriques()
    slo_publication(m, tmp_path, datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc))
    assert "gazette_slo_publication_jours 2" in m.texte()
    assert "gazette_slo_publication_part 0.5" in m.texte()
