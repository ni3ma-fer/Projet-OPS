"""Contrôles de qualité : des faits vérifiés sur les vraies données après chaque passage.

Ce ne sont pas des tests de code (ceux-là tournent en CI sur une fixture) : ils tournent en
exploitation, publient leurs chiffres en métriques et alertent quand un fait est faux.

Choix : des assertions maison (trois requêtes SQL et des seuils) plutôt qu'un outil dédié
(Great Expectations, Soda) : trois faits ne justifient pas une dépendance lourde de plus
dans l'image Airflow. À réévaluer si les contrôles se multiplient.

    python -m gazette.controles --test-alerte    (envoie une alerte de test au canal)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import smtplib
import ssl
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from gazette.regles import SEUIL_POIDS_SOURCE, part_max_hors_doublons, regles_lourdes

SEUIL_REJET = float(os.getenv("QUALITE_SEUIL_REJET", "0.8"))
SEUIL_REGLE = float(os.getenv("QUALITE_SEUIL_REGLE", str(SEUIL_POIDS_SOURCE)))
MIN_ENTRES_POUR_TAUX = 5  # une source avec 2 items et 2 rejets ne doit pas réveiller l'équipe
TOLERANCE_FUTUR = timedelta(minutes=5)
RAPPEL_ALERTE = timedelta(hours=6)  # même alerte : au plus une fois toutes les 6 h


@dataclass
class Controle:
    nom: str
    ok: bool
    valeur: float
    seuil: float
    detail: str | None = None


# ---- Mesures (SQL) ----
def mesurer(conn, maintenant: datetime) -> dict:
    dates_futures = conn.execute(
        "SELECT count(*) FROM articles_propres WHERE publie_le > %s",
        (maintenant + TOLERANCE_FUTUR,),
    ).fetchone()[0]
    from gazette.regles import GABARIT

    # « titre vide » au sens de R06 : vide, ou gabarit du CMS jamais rempli
    titres_vides = conn.execute(
        "SELECT count(*) FROM articles_propres WHERE btrim(titre) = '' OR titre ~ %s",
        (GABARIT.pattern,),
    ).fetchone()[0]
    gardes_24h = conn.execute(
        "SELECT count(*) FROM articles_propres WHERE nettoye_le >= %s",
        (maintenant - timedelta(hours=24),),
    ).fetchone()[0]
    return {"dates_futures": dates_futures, "titres_vides": titres_vides, "gardes_24h": gardes_24h}


# ---- Évaluation (pure) ----
def evaluer(mesures: dict, par_source: dict, seuil_rejet: float = SEUIL_REJET,
            seuil_regle: float = SEUIL_REGLE) -> list[Controle]:
    """Les faits du TD : aucune date future, aucun titre vide, taux de rejet ≤ seuil par source.
    Plus un garde-fou : la table propre a reçu des articles dans les dernières 24 h."""
    taux = {
        source: s["rejetes"] / (s["gardes"] + s["rejetes"])
        for source, s in par_source.items()
        if s["gardes"] + s["rejetes"] >= MIN_ENTRES_POUR_TAUX
    }
    fautives = {s: t for s, t in taux.items() if t > seuil_rejet}
    pire = max(taux.values(), default=0.0)
    # Une règle de contenu qui domine une source est suspecte : on va lire ses articles. Les
    # doublons (R09, R10) sont exclus : entre titres d'un même groupe, c'est attendu.
    lourdes = [x for x in regles_lourdes(par_source, seuil_regle) if not x["doublon"]]
    max_regle = part_max_hors_doublons(par_source)
    return [
        Controle("aucune_date_future", mesures["dates_futures"] == 0, mesures["dates_futures"], 0,
                 f"{mesures['dates_futures']} article(s) propre(s) daté(s) dans le futur"
                 if mesures["dates_futures"] else None),
        Controle("aucun_titre_vide", mesures["titres_vides"] == 0, mesures["titres_vides"], 0,
                 f"{mesures['titres_vides']} titre(s) vide(s)" if mesures["titres_vides"] else None),
        Controle("taux_rejet_par_source", not fautives, round(pire, 3), seuil_rejet,
                 ", ".join(f"{s} {t:.0%}" for s, t in sorted(fautives.items(), key=lambda x: -x[1]))
                 or None),
        Controle("poids_regle_par_source", not lourdes,
                 round(max_regle["part"], 3) if max_regle else 0.0, seuil_regle,
                 ", ".join(f"{x['regle']} {x['part']:.0%} de {x['source']} ({x['rejets']}/{x['entres']})"
                           for x in lourdes) or None),
        Controle("articles_propres_alimentee", mesures["gardes_24h"] > 0, mesures["gardes_24h"], 1,
                 None if mesures["gardes_24h"] else "aucun article propre depuis 24 h"),
    ]


# ---- Métriques (format texte Prometheus, collecté au TD 8) ----
def format_prometheus(controles: list[Controle], stats: dict) -> str:
    lignes = [
        "# HELP gazette_qualite_controle_ok 1 si le fait est vrai, 0 sinon",
        "# TYPE gazette_qualite_controle_ok gauge",
        *(f'gazette_qualite_controle_ok{{controle="{c.nom}"}} {int(c.ok)}' for c in controles),
        "# HELP gazette_qualite_controle_valeur Valeur mesurée par le contrôle",
        "# TYPE gazette_qualite_controle_valeur gauge",
        *(f'gazette_qualite_controle_valeur{{controle="{c.nom}"}} {c.valeur:g}' for c in controles),
        "# HELP gazette_qualite_articles Articles du jour par statut",
        "# TYPE gazette_qualite_articles gauge",
        f'gazette_qualite_articles{{statut="entres"}} {stats["entres"]}',
        f'gazette_qualite_articles{{statut="gardes"}} {stats["gardes"]}',
        f'gazette_qualite_articles{{statut="rejetes"}} {stats["rejetes"]}',
        "# HELP gazette_qualite_rejets Rejets du jour par règle",
        "# TYPE gazette_qualite_rejets gauge",
        *(f'gazette_qualite_rejets{{regle="{r}"}} {n}' for r, n in stats["par_regle"].items()),
    ]
    return "\n".join(lignes) + "\n"


def ecrire_metriques(texte: str, dossier: Path) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "qualite.prom"
    temporaire = chemin.with_suffix(".prom.tmp")
    temporaire.write_text(texte, encoding="utf-8")
    temporaire.replace(chemin)
    return chemin


# ---- Alerte ----
def message_alerte(echecs: list[Controle], passage_id: int | None) -> str:
    lignes = [f"🚨 La gazette : {len(echecs)} contrôle(s) de qualité en échec"
              + (f" (passage {passage_id})" if passage_id else "")]
    lignes += [f"• {c.nom} : valeur {c.valeur:g}, seuil {c.seuil:g}"
               + (f" — {c.detail}" if c.detail else "") for c in echecs]
    return "\n".join(lignes)


def signature(echecs: list[Controle]) -> str:
    """Empreinte de l'ensemble des faits en échec : une alerte différente part tout de suite."""
    return hashlib.sha256("|".join(sorted(c.nom for c in echecs)).encode()).hexdigest()[:12]


def doit_alerter(sig: str, precedente: dict, maintenant: datetime) -> bool:
    """Anti-spam : pas deux fois la même alerte en moins de RAPPEL_ALERTE."""
    if precedente.get("signature") != sig:
        return True
    return maintenant - datetime.fromisoformat(precedente["envoyee_le"]) >= RAPPEL_ALERTE


def construire_mail(sujet: str, texte: str, expediteur: str, destinataires: list[str]) -> EmailMessage:
    mail = EmailMessage()
    mail["Subject"] = sujet
    mail["From"] = expediteur
    mail["To"] = ", ".join(destinataires)
    mail.set_content(texte)  # UTF-8 : accents et emoji passent
    return mail


def envoyer_mail(sujet: str, texte: str) -> bool:
    """Envoie l'alerte par SMTP (ALERTE_SMTP_*, ALERTE_MAIL_TO). False si non configuré.

    Port 465 : SSL direct ; autre port (587 par défaut) : STARTTLS. Avec Gmail, le mot de passe
    est un « mot de passe d'application », jamais celui du compte.
    """
    hote = os.getenv("ALERTE_SMTP_HOST")
    destinataires = [d.strip() for d in os.getenv("ALERTE_MAIL_TO", "").split(",") if d.strip()]
    if not hote or not destinataires:
        return False
    port = int(os.getenv("ALERTE_SMTP_PORT", "587"))
    utilisateur = os.getenv("ALERTE_SMTP_USER")
    expediteur = os.getenv("ALERTE_MAIL_FROM") or utilisateur or "gazette@localhost"
    mail = construire_mail(sujet, texte, expediteur, destinataires)
    contexte = ssl.create_default_context()
    if port == 465:
        serveur = smtplib.SMTP_SSL(hote, port, timeout=15, context=contexte)
    else:
        serveur = smtplib.SMTP(hote, port, timeout=15)
    with serveur:
        if port != 465:
            serveur.starttls(context=contexte)
        if utilisateur:
            serveur.login(utilisateur, os.getenv("ALERTE_SMTP_PASSWORD", ""))
        serveur.send_message(mail)
    return True


def envoyer_webhook(texte: str, url: str | None = None) -> bool:
    """POST vers un webhook Discord ou Slack (ALERTE_WEBHOOK_URL). False si non configuré."""
    url = url or os.getenv("ALERTE_WEBHOOK_URL")
    if not url:
        return False
    corps = json.dumps({"content": texte, "text": texte}).encode()  # Discord lit content, Slack text
    requete = urllib.request.Request(
        url, data=corps, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "LaGazette-alertes/0.1"},
    )
    with urllib.request.urlopen(requete, timeout=10) as reponse:
        return 200 <= reponse.status < 300


def envoyer_alerte(texte: str) -> list[str]:
    """Envoie l'alerte sur tous les canaux configurés (mail, puis webhook). Renvoie les canaux
    qui l'ont reçue ; liste vide = aucun canal configuré."""
    sujet = texte.splitlines()[0].replace("🚨 ", "[ALERTE] ")
    canaux = []
    if envoyer_mail(sujet, texte):
        canaux.append("mail")
    if envoyer_webhook(texte):
        canaux.append("webhook")
    return canaux


# ---- Tâche complète ----
def controler(conn, passage_id: int, maintenant: datetime | None = None) -> dict:
    """Mesure, enregistre les contrôles, écrit métriques et rapport, alerte si un fait est faux."""
    from gazette.journal import journaliser
    from gazette.qualite import dossier_rapports, ecrire_rapport, rendre_rapport, stats_jour
    from gazette.stockage import dossier_etat

    maintenant = maintenant or datetime.now(timezone.utc)
    stats = stats_jour(conn, maintenant.date())
    controles = evaluer(mesurer(conn, maintenant), stats["par_source"])
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO controles (passage_id, nom, ok, valeur, seuil, detail)"
            " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (passage_id, nom) DO UPDATE"
            " SET ok = EXCLUDED.ok, valeur = EXCLUDED.valeur, detail = EXCLUDED.detail",
            [(passage_id, c.nom, c.ok, c.valeur, c.seuil, c.detail) for c in controles],
        )
    metriques = ecrire_metriques(
        format_prometheus(controles, stats),
        Path(os.getenv("METRIQUES_DIR", "data/metriques")),
    )
    rapport = ecrire_rapport(
        rendre_rapport(stats, [asdict(c) for c in controles]), dossier_rapports(), maintenant.date()
    )
    echecs = [c for c in controles if not c.ok]
    alerte = "aucune"
    if echecs:
        etat = dossier_etat() / "derniere_alerte.json"
        precedente = json.loads(etat.read_text(encoding="utf-8")) if etat.exists() else {}
        sig = signature(echecs)
        if not doit_alerter(sig, precedente, maintenant):
            alerte = "deja_envoyee"
        else:
            try:
                canaux = envoyer_alerte(message_alerte(echecs, passage_id))
            except (OSError, smtplib.SMTPException) as exc:
                # SMTP ou webhook injoignable : on le dit, sans masquer les contrôles
                envoyee, alerte = False, f"echec_envoi: {exc}"
            else:
                envoyee = bool(canaux)
                alerte = f"envoyee ({', '.join(canaux)})" if canaux else "non_configuree"
            if envoyee:
                etat.parent.mkdir(parents=True, exist_ok=True)
                etat.write_text(
                    json.dumps({"signature": sig, "envoyee_le": maintenant.isoformat()}),
                    encoding="utf-8",
                )
    resultat = {
        "evenement": "controles_qualite", "passage_id": passage_id,
        "ok": not echecs, "echecs": [c.nom for c in echecs], "alerte": alerte,
        "controles": [asdict(c) for c in controles],
        "rapport": str(rapport), "metriques": str(metriques),
    }
    journaliser(resultat)
    return resultat


def main() -> None:
    parser = argparse.ArgumentParser(description="Contrôles de qualité de La gazette")
    parser.add_argument("--test-alerte", action="store_true", help="envoie une alerte de test")
    args = parser.parse_args()
    if args.test_alerte:
        faux = Controle("test_alerte", False, 1, 0, "alerte de test déclenchée à la main")
        canaux = envoyer_alerte(message_alerte([faux], None))
        print(f"alerte envoyée : {', '.join(canaux)}" if canaux
              else "aucun canal configuré (ALERTE_SMTP_HOST + ALERTE_MAIL_TO, ou ALERTE_WEBHOOK_URL)")
        raise SystemExit(0 if canaux else 1)
    parser.print_help()


if __name__ == "__main__":
    main()
