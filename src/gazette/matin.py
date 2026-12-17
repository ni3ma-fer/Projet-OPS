"""Enchaînement de 7 h (TD 7) : regroupement évalué -> édition -> contrôles -> publication.

La collecte, le nettoyage et le regroupement tournent toute la journée (DAG ``collecte_sources``,
toutes les 30 min). À 7 h, le DAG ``edition_du_matin`` :

  1. vérifie que le dernier regroupement publié est récent et accepté par l'évaluation du TD 6 ;
     sinon il le refait (regroupement + évaluation + promotion éventuelle) ;
  2. génère l'édition, la contrôle et la publie (gazette.livraison) ;
  3. écrit les métriques (durée de chaque étape, volumes, heure de publication).

    python -m gazette.matin                         (l'enchaînement complet, comme le DAG)
    python -m gazette.matin --sans-publier          (génère et contrôle seulement)
    python -m gazette.matin --hors-horaire          (exécution manuelle : l'heure limite ne bloque pas)
    python -m gazette.matin --forcer-regroupement   (refait le regroupement même s'il est récent)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from gazette.controles_sortie import charger_config
from gazette.edition import chemin_courant, dossier_editions, fuseau_paris, generer
from gazette.livraison import chemin_rapport, livrer

AGE_MAX_REGROUPEMENT = timedelta(minutes=45)  # la collecte regroupe toutes les 30 min
STATUTS = ("publiee", "verifiee", "refusee", "deja_publiee", "erreur")
ETAPES = ("regroupement", "generation", "controles", "publication", "total")


# ---- 1. Regroupement évalué ----
def regroupement_a_jour(
    execute_le: datetime | None,
    verdict: str | None,
    maintenant: datetime,
    age_max: timedelta = AGE_MAX_REGROUPEMENT,
) -> bool:
    """Le regroupement publié est-il récent et accepté par l'évaluation ?"""
    if execute_le is None or verdict != "accepte":
        return False
    return timedelta(0) <= maintenant - execute_le <= age_max


def dernier_regroupement(conn) -> dict[str, Any] | None:
    """Le run dont les thèmes sont en base (celui que l'édition va lire)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT r.run_id, r.execute_le, r.verdict, r.version_modele, r.nb_articles
            FROM runs_clustering r
            WHERE r.run_id = (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
            """
        )
        ligne = cur.fetchone()
    if ligne is None:
        return None
    cles = ("run_id", "execute_le", "verdict", "version_modele", "nb_articles")
    return dict(zip(cles, ligne, strict=True))


def _cycle_complet(conn, maintenant: datetime) -> dict[str, Any]:
    from gazette.cycle import executer_cycle  # charge le clustering : import tardif

    return executer_cycle(conn, maintenant)


def preparer_regroupement(
    conn,
    maintenant: datetime | None = None,
    forcer: bool = False,
    age_max: timedelta = AGE_MAX_REGROUPEMENT,
    lire: Callable[[Any], dict[str, Any] | None] = dernier_regroupement,
    cycle: Callable[[Any, datetime], dict[str, Any]] = _cycle_complet,
) -> dict[str, Any]:
    """Réutilise le regroupement de la collecte s'il est récent et accepté, sinon le refait."""
    maintenant = maintenant or datetime.now(timezone.utc)
    debut = time.monotonic()
    run = lire(conn)
    if not forcer and run and regroupement_a_jour(
        run["execute_le"], run["verdict"], maintenant, age_max
    ):
        age = round((maintenant - run["execute_le"]).total_seconds() / 60)
        return {
            "evenement": "regroupement_evalue", "reutilise": True, "run_id": run["run_id"],
            "version_modele": run["version_modele"], "verdict": run["verdict"],
            "age_min": age, "decisions": [], "duree_s": round(time.monotonic() - debut, 2),
        }
    bilan = cycle(conn, maintenant)
    apres = lire(conn) or {}
    return {
        "evenement": "regroupement_evalue", "reutilise": False,
        "run_id": apres.get("run_id"), "version_modele": apres.get("version_modele"),
        "verdict": apres.get("verdict"), "age_min": 0,
        "run_publie": bilan.get("run_publie"), "decisions": bilan.get("decisions", []),
        "duree_s": round(time.monotonic() - debut, 2),
    }


# ---- 2. Métriques (format texte Prometheus, collecté au TD 8) ----
def dossier_metriques() -> Path:
    return Path(os.getenv("METRIQUES_DIR", "data/metriques"))


def lire_rapport(dossier: Path, jour: date) -> dict[str, Any] | None:
    chemin = chemin_rapport(dossier, jour)
    if not chemin.exists():
        return None
    return json.loads(chemin.read_text(encoding="utf-8"))


def format_prometheus(
    rapport: dict[str, Any] | None,
    regroupement: dict[str, Any] | None,
    derniere_publication: float | None,
) -> str:
    """Durée de chaque étape, volumes, statut, contrôles, heure de publication."""
    rapport = rapport or {}
    statut = rapport.get("statut", "erreur")
    durees = dict(rapport.get("durees", {}))
    durees["regroupement"] = (regroupement or {}).get("duree_s", 0.0)
    durees["total"] = round(durees["regroupement"] + rapport.get("duree_s", 0.0), 2)
    lignes = [
        "# HELP gazette_edition_duree_secondes Durée de chaque étape de l'enchaînement de 7 h",
        "# TYPE gazette_edition_duree_secondes gauge",
        *(f'gazette_edition_duree_secondes{{etape="{e}"}} {durees.get(e, 0.0):g}' for e in ETAPES),
        "# HELP gazette_edition_statut 1 pour le statut de la dernière livraison, 0 pour les autres",
        "# TYPE gazette_edition_statut gauge",
        *(f'gazette_edition_statut{{statut="{s}"}} {int(s == statut)}' for s in STATUTS),
        "# HELP gazette_edition_volume Volumes de la dernière édition",
        "# TYPE gazette_edition_volume gauge",
        f'gazette_edition_volume{{type="themes"}} {rapport.get("nb_themes", 0)}',
        f'gazette_edition_volume{{type="themes_ecartes"}} {len(rapport.get("themes_ecartes", []))}',
        f'gazette_edition_volume{{type="articles_affiches"}} {rapport.get("nb_articles_affiches", 0)}',
        f'gazette_edition_volume{{type="articles_fenetre"}} {rapport.get("nb_articles_fenetre", 0)}',
        f'gazette_edition_volume{{type="sources"}} {rapport.get("nb_sources", 0)}',
        "# HELP gazette_edition_controle_ok 1 si le contrôle en sortie passe, 0 sinon",
        "# TYPE gazette_edition_controle_ok gauge",
        *(f'gazette_edition_controle_ok{{controle="{c["nom"]}"}} {int(c["ok"])}'
          for c in rapport.get("controles", [])),
        "# HELP gazette_edition_regroupement_reutilise 1 si le regroupement de la collecte a servi",
        "# TYPE gazette_edition_regroupement_reutilise gauge",
        f"gazette_edition_regroupement_reutilise {int(bool((regroupement or {}).get('reutilise')))}",
    ]
    termine = rapport.get("termine_le")
    if termine:
        lignes += [
            "# HELP gazette_edition_generation_terminee_timestamp_seconds Fin de la génération",
            "# TYPE gazette_edition_generation_terminee_timestamp_seconds gauge",
            ("gazette_edition_generation_terminee_timestamp_seconds "
             f"{datetime.fromisoformat(termine).timestamp():.0f}"),
        ]
    if derniere_publication is not None:
        lignes += [
            "# HELP gazette_edition_derniere_publication_timestamp_seconds Dernière édition publiée",
            "# TYPE gazette_edition_derniere_publication_timestamp_seconds gauge",
            f"gazette_edition_derniere_publication_timestamp_seconds {derniere_publication:.0f}",
        ]
    return "\n".join(lignes) + "\n"


def derniere_publication(dossier: Path) -> float | None:
    """Heure de la dernière publication = celle de la page courante (URL stable)."""
    courant = chemin_courant(dossier)
    return courant.stat().st_mtime if courant.exists() else None


def ecrire_metriques(texte: str, dossier: Path) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / "edition.prom"
    temporaire = chemin.with_suffix(".prom.tmp")
    temporaire.write_text(texte, encoding="utf-8")
    temporaire.replace(chemin)
    return chemin


def metriques_du_matin(regroupement: dict[str, Any] | None, dossier: Path, jour: date) -> Path:
    """Écrit edition.prom à partir du rapport du jour (présent même si l'édition est refusée)."""
    texte = format_prometheus(
        lire_rapport(dossier, jour), regroupement, derniere_publication(dossier)
    )
    return ecrire_metriques(texte, dossier_metriques())


def resume_durees(rapport: dict[str, Any], regroupement: dict[str, Any]) -> str:
    d = rapport["durees"]
    reutilise = " (réutilisé)" if regroupement.get("reutilise") else ""
    total = regroupement["duree_s"] + rapport["duree_s"]
    return (
        f"regroupement évalué : {regroupement['duree_s']:.1f} s{reutilise}\n"
        f"génération          : {d['generation']:.2f} s\n"
        f"contrôles           : {d['controles']:.2f} s\n"
        f"publication         : {d['publication']:.2f} s\n"
        f"total               : {total:.1f} s"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enchaînement de 7 h : regroupement, édition, publication.")
    parser.add_argument("--dossier", type=Path, default=None, help="défaut : EDITIONS_DIR")
    parser.add_argument("--sans-publier", action="store_true", help="générer et contrôler seulement")
    parser.add_argument("--hors-horaire", action="store_true",
                        help="exécution manuelle : l'heure limite ne bloque pas")
    parser.add_argument("--forcer-regroupement", action="store_true",
                        help="refaire le regroupement même s'il est récent")
    args = parser.parse_args(argv)

    from gazette.db import connexion
    from gazette.journal import journaliser

    cfg = charger_config()
    dossier = args.dossier or dossier_editions()
    with connexion() as conn:
        regroupement = preparer_regroupement(conn, forcer=args.forcer_regroupement)
    journaliser(regroupement)
    with connexion(os.getenv("DATABASE_URL_LECTURE")) as conn:  # lecture seule
        rapport = livrer(
            lambda: generer(conn, fraicheur_heures=cfg["fraicheur_heures"]),
            dossier,
            cfg,
            ignorer={"heure_limite"} if args.hors_horaire else (),
            publier_si_ok=not args.sans_publier,
        )
    texte = rapport.pop("texte")
    jour = date.fromisoformat(rapport["date"])
    metriques = metriques_du_matin(regroupement, dossier, jour)
    print(texte)
    print()
    print(resume_durees(rapport, regroupement))
    print(f"métriques           : {metriques}")
    journaliser({k: v for k, v in rapport.items() if k != "controles"})
    return 2 if rapport["statut"] == "refusee" else 0


def jour_paris(maintenant: datetime | None = None) -> date:
    return (maintenant or datetime.now(timezone.utc)).astimezone(fuseau_paris()).date()


if __name__ == "__main__":
    sys.exit(main())
