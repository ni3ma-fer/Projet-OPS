"""Rapport, lecture du brut et contrôles : la partie pure, sans base de données."""

import json
from datetime import datetime, timedelta, timezone
from typing import ClassVar

from gazette.controles import (
    Controle,
    doit_alerter,
    evaluer,
    format_prometheus,
    message_alerte,
    signature,
)
from gazette.migrations import DOSSIER, lister
from gazette.qualite import compter_reprises, ecrire_rapport, lire_brut, rendre_rapport
from gazette.regles import regles_lourdes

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


GROSSE = {
    "Le Dauphiné Libéré": {"gardes": 12, "rejetes": 8,
                           "regles": {"R05_rubrique": 6, "R09_doublon_exact": 2}},
    "Le Progrès": {"gardes": 8, "rejetes": 12, "regles": {"R09_doublon_exact": 12}},
}


def test_une_regle_de_contenu_dominante_declenche_le_controle():
    # R05 retire 30 % de 20 entrées : 6/20 = 0,30 n'est pas « plus de » ; 7/20 l'est
    ok = {c.nom: c for c in evaluer(MESURES_OK, GROSSE)}
    assert ok["poids_regle_par_source"].ok and ok["poids_regle_par_source"].valeur == 0.3
    lourde = {**GROSSE, "Le Dauphiné Libéré": {"gardes": 12, "rejetes": 8,
                                               "regles": {"R05_rubrique": 7, "R09_doublon_exact": 1}}}
    echec = {c.nom: c for c in evaluer(MESURES_OK, lourde)}["poids_regle_par_source"]
    assert not echec.ok and "R05_rubrique 35% de Le Dauphiné Libéré (7/20)" in echec.detail


def test_les_doublons_ne_declenchent_pas_le_controle():
    # Le Progrès : R09 retire 60 % de la source, mais c'est un doublon entre titres d'un groupe
    assert {c.nom: c for c in evaluer(MESURES_OK, GROSSE)}["poids_regle_par_source"].ok


def test_le_poids_ignore_les_petites_sources():
    petite = {"Slate.fr": {"gardes": 1, "rejetes": 6, "regles": {"R05_rubrique": 6}}}  # 7 < 10
    assert {c.nom: c for c in evaluer(MESURES_OK, petite)}["poids_regle_par_source"].ok


def test_rapport_liste_les_regles_a_regarder_avec_des_exemples():
    lourdes = regles_lourdes(GROSSE, seuil=0.25)
    lourdes[0]["exemples"] = ["Insolite. La tarte | Thanksgiving"]
    texte = rendre_rapport({**STATS, "lourdes": lourdes}, [])
    assert "## Règles à regarder" in texte
    assert "| `R09_doublon_exact` | Le Progrès | 12/20 | 60 % | doublon : attendu" in texte
    assert "| `R05_rubrique` | Le Dauphiné Libéré | 6/20 | 30 % | règle de contenu" in texte
    assert "Insolite. La tarte / Thanksgiving" in texte  # le | est neutralisé


def test_rapport_sans_regle_lourde_le_dit():
    assert "Aucune règle ne retire plus de 30 %" in rendre_rapport(STATS, [])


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


class FauxCurseur:
    def __init__(self):
        self.appels = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def executemany(self, sql, lignes):
        self.appels.append((sql, list(lignes)))


class FausseConnexion:
    def __init__(self):
        self.curseur = FauxCurseur()

    def cursor(self):
        return self.curseur


def test_compter_reprises_regroupe_par_article_original():
    rejetes = [
        {"regle": "R09_doublon_exact", "original": "justice proces sarkozy"},
        {"regle": "R09_doublon_exact", "original": "justice proces sarkozy"},
        {"regle": "R10_doublon_approx", "original": "chili sportifs arretes"},
        {"regle": "R03_jeux", "original": None},
    ]
    conn = FausseConnexion()
    assert compter_reprises(conn, rejetes, MAINTENANT) == 3
    sql, lignes = conn.curseur.appels[0]
    assert "nb_reprises = nb_reprises + %s" in sql
    limite = MAINTENANT - timedelta(hours=48)
    assert sorted(lignes) == [
        (1, "chili sportifs arretes", limite), (2, "justice proces sarkozy", limite),
    ]


def test_compter_reprises_sans_doublon_ne_touche_pas_la_base():
    conn = FausseConnexion()
    assert compter_reprises(conn, [{"regle": "R03_jeux", "original": None}], MAINTENANT) == 0
    assert conn.curseur.appels == []


def test_rapport_montre_les_articles_les_plus_repris():
    stats = {**STATS, "repris": [{"source": "L'Alsace", "titre": "Procès | Sarkozy", "nb_reprises": 5}]}
    texte = rendre_rapport(stats, [])
    assert "## Les articles les plus repris par d'autres titres" in texte
    assert "| L'Alsace | Procès / Sarkozy | 5 |" in texte
    assert "plus repris" not in rendre_rapport(STATS, [])  # absent sans reprise


def test_migration_003_ajoute_nb_reprises():
    assert [v for v, _ in lister()][2] == "003_reprises"
    sql = (DOSSIER / "003_reprises.sql").read_text(encoding="utf-8")
    assert "ADD COLUMN nb_reprises" in sql and "DEFAULT 0" in sql


def test_migration_002_cree_les_tables_du_td():
    assert [v for v, _ in lister()][:2] == ["001_sources", "002_qualite"]
    sql = (DOSSIER / "002_qualite.sql").read_text(encoding="utf-8")
    for table in ("articles_propres", "rejets", "passages_qualite", "controles"):
        assert f"CREATE TABLE {table}" in sql


class _FauxSMTP:
    """Remplace smtplib.SMTP : enregistre ce qui serait envoyé, sans réseau."""
    envoyes: ClassVar[list] = []

    def __init__(self, hote, port, timeout=None):
        self.hote, self.port, self.tls, self.login_ = hote, port, False, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.tls = True

    def login(self, utilisateur, mot_de_passe):
        self.login_ = (utilisateur, mot_de_passe)

    def send_message(self, mail):
        _FauxSMTP.envoyes.append((self, mail))


def test_alerte_par_mail(monkeypatch):
    from gazette import controles

    _FauxSMTP.envoyes = []
    monkeypatch.setattr(controles.smtplib, "SMTP", _FauxSMTP)
    monkeypatch.delenv("ALERTE_WEBHOOK_URL", raising=False)
    monkeypatch.setenv("ALERTE_SMTP_HOST", "smtp.exemple.fr")
    monkeypatch.setenv("ALERTE_SMTP_USER", "gazette@exemple.fr")
    monkeypatch.setenv("ALERTE_SMTP_PASSWORD", "secret")
    monkeypatch.setenv("ALERTE_MAIL_TO", "a@exemple.fr, b@exemple.fr")

    texte = message_alerte([Controle("aucun_titre_vide", False, 2, 0, "2 titre(s) vide(s)")], 7)
    assert controles.envoyer_alerte(texte) == ["mail"]
    serveur, mail = _FauxSMTP.envoyes[0]
    assert (serveur.hote, serveur.port, serveur.tls) == ("smtp.exemple.fr", 587, True)
    assert serveur.login_ == ("gazette@exemple.fr", "secret")
    assert mail["To"] == "a@exemple.fr, b@exemple.fr"
    assert mail["Subject"].startswith("[ALERTE] La gazette : 1 contrôle")
    assert "aucun_titre_vide" in mail.get_content()


def test_alerte_sans_canal_configure(monkeypatch):
    from gazette import controles

    for variable in ("ALERTE_SMTP_HOST", "ALERTE_MAIL_TO", "ALERTE_WEBHOOK_URL"):
        monkeypatch.delenv(variable, raising=False)
    assert controles.envoyer_alerte("test") == []
