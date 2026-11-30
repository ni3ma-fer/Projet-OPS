"""Rapport, lecture du brut et contrôles : la partie pure, sans base de données."""

import json
from datetime import datetime, timedelta, timezone

from gazette.controles import (
    Controle,
    doit_alerter,
    evaluer,
    format_prometheus,
    message_alerte,
    signature,
)
from gazette.migrations import DOSSIER, lister
from gazette.qualite import ecrire_rapport, lire_brut, rendre_rapport

MAINTENANT = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
STATS = {
    "jour": "2026-11-30", "passages": 2, "entres": 20, "gardes": 12, "rejetes": 8,
    "par_regle": {"R09_doublon_exact": 6, "R03_jeux": 2},
    "par_source": {
        "Le Progrès": {"gardes": 1, "rejetes": 7, "regles": {"R09_doublon_exact": 5, "R03_jeux": 2}},
        "Le Monde": {"gardes": 11, "rejetes": 1, "regles": {"R09_doublon_exact": 1}},
    },
    "top5": [{"regle": "R09_doublon_exact", "source": "Le Progrès", "nombre": 5,
              "exemple": "Justice. Procès | Sarkozy", "detail": "même titre que L'Alsace"}],
}
MESURES_OK = {"dates_futures": 0, "titres_vides": 0, "gardes_24h": 12}


def test_lire_brut_garde_la_trace_du_fichier(tmp_path):
    dossier = tmp_path / "dt=2026-11-30"
    dossier.mkdir()
    (dossier / "le-monde.jsonl").write_text(json.dumps({"id": "a"}) + "\n\n", encoding="utf-8")
    assert lire_brut(tmp_path) == [{"id": "a", "fichier_brut": "dt=2026-11-30/le-monde.jsonl"}]


def test_rapport_dit_entres_gardes_rejetes_par_regle_par_source_et_top5():
    texte = rendre_rapport(STATS, [])
    assert "| 20 | 12 | 8 | 40 % |" in texte
    assert "| `R09_doublon_exact` | 6 | 75 % |" in texte
    assert "| `R01_publi` | 0 | 0 % |" in texte  # une règle qui ne rejette rien apparaît aussi
    assert "| Le Progrès | 8 | 1 | 7 | 88 % |" in texte
    assert texte.index("Le Progrès") < texte.index("| Le Monde")  # pire taux en premier
    assert "Justice. Procès / Sarkozy" in texte  # pas de | qui casserait le tableau


def test_ecrire_rapport(tmp_path):
    chemin = ecrire_rapport("# ok\n", tmp_path, MAINTENANT.date())
    assert chemin.name == "qualite-2026-11-30.md"
    assert chemin.read_text(encoding="utf-8") == "# ok\n"


def test_controles_ok():
    assert all(c.ok for c in evaluer(MESURES_OK, {"Le Monde": STATS["par_source"]["Le Monde"]}))


def test_controles_detectent_les_faits_faux():
    mesures = {"dates_futures": 2, "titres_vides": 1, "gardes_24h": 0}
    echecs = {c.nom: c for c in evaluer(mesures, STATS["par_source"]) if not c.ok}
    assert set(echecs) == {"aucune_date_future", "aucun_titre_vide", "taux_rejet_par_source",
                           "articles_propres_alimentee"}
    assert "Le Progrès 88%" in echecs["taux_rejet_par_source"].detail


def test_taux_de_rejet_ignore_les_petites_sources():
    petite = {"Slate.fr": {"gardes": 0, "rejetes": 3, "regles": {}}}
    assert all(c.ok for c in evaluer(MESURES_OK, petite))


def test_metriques_prometheus():
    texte = format_prometheus(evaluer(MESURES_OK, {}), STATS)
    assert 'gazette_qualite_controle_ok{controle="aucune_date_future"} 1' in texte
    assert 'gazette_qualite_rejets{regle="R09_doublon_exact"} 6' in texte
    assert texte.endswith("\n")


def test_alerte_anti_spam():
    echecs = [Controle("aucun_titre_vide", False, 1, 0)]
    sig = signature(echecs)
    il_y_a_1h = {"signature": sig, "envoyee_le": (MAINTENANT - timedelta(hours=1)).isoformat()}
    il_y_a_7h = {"signature": sig, "envoyee_le": (MAINTENANT - timedelta(hours=7)).isoformat()}
    assert doit_alerter(sig, {}, MAINTENANT)
    assert not doit_alerter(sig, il_y_a_1h, MAINTENANT)
    assert doit_alerter(sig, il_y_a_7h, MAINTENANT)
    assert doit_alerter("autre", il_y_a_1h, MAINTENANT)  # un nouveau fait faux part tout de suite
    assert "aucun_titre_vide" in message_alerte(echecs, 42)


def test_migration_002_cree_les_tables_du_td():
    assert [v for v, _ in lister()][:2] == ["001_sources", "002_qualite"]
    sql = (DOSSIER / "002_qualite.sql").read_text(encoding="utf-8")
    for table in ("articles_propres", "rejets", "passages_qualite", "controles"):
        assert f"CREATE TABLE {table}" in sql
