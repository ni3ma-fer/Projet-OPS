"""Livraison de l'édition (TD 7) : générer, contrôler, puis publier — ou refuser avec une trace.

    python -m gazette.livraison                      (génère et contrôle, ne publie pas)
    python -m gazette.livraison --publier            (publie si tous les contrôles passent)
    python -m gazette.livraison --publier --hors-horaire
        (exécution manuelle hors de la plage de 7 h : l'heure limite est mesurée mais ne bloque pas)

Code de sortie : 0 si l'édition est publiée (ou vérifiée), 2 si un contrôle bloquant a échoué.
``controles/AAAA-MM-JJ.json`` est la trace qui dit pourquoi une édition a paru, ou pourquoi
elle a été refusée ; une fois l'édition publiée, elle n'est plus remplacée. Chaque exécution
ajoute aussi une ligne à ``controles/historique.jsonl``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import date, datetime, timezone, tzinfo
from pathlib import Path
from typing import Any

from gazette.controles_sortie import (
    bloquants,
    charger_config,
    resume,
    verifier,
)
from gazette.edition import (
    Edition,
    _ecrire_atomique,
    chemin_archive,
    dossier_editions,
    ecrire_brouillon,
    fuseau_paris,
    generer,
    publier,
    rendre_html,
)

STATUTS = ("publiee", "verifiee", "refusee", "deja_publiee")


def chemin_rapport(dossier: Path, jour: date) -> Path:
    return dossier / "controles" / f"{jour.isoformat()}.json"


def tracer(rapport: dict[str, Any], dossier: Path, jour: date) -> None:
    """Historique de toutes les exécutions ; la trace d'une publication est conservée."""
    chemin = chemin_rapport(dossier, jour)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with (chemin.parent / "historique.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rapport, ensure_ascii=False) + "\n")
    if chemin.exists() and json.loads(chemin.read_text(encoding="utf-8"))["statut"] == "publiee":
        return
    _ecrire_atomique(chemin, json.dumps(rapport, ensure_ascii=False, indent=2) + "\n")


def livrer(
    generateur: Callable[[], Edition],
    dossier: Path,
    cfg: dict[str, Any],
    horloge: Callable[[], datetime] | None = None,
    ignorer: Iterable[str] = (),
    publier_si_ok: bool = True,
    fuseau: tzinfo | None = None,
) -> dict[str, Any]:
    """Génère le brouillon, le contrôle, le publie si tout passe, et écrit le rapport."""
    horloge = horloge or (lambda: datetime.now(timezone.utc))
    fuseau = fuseau or fuseau_paris()
    debut = time.monotonic()

    edition = generateur()
    page = rendre_html(edition, fuseau)
    ecrire_brouillon(page, edition.date, dossier)
    termine_le = horloge()
    t_generation = time.monotonic()

    resultats = verifier(edition, page, cfg, termine_le, ignorer, fuseau)
    refus = bloquants(resultats)
    t_controles = time.monotonic()
    publiee_le = None
    if refus:
        statut = "refusee"
    elif not publier_si_ok:
        statut = "verifiee"
    elif chemin_archive(dossier, edition.date).exists():
        statut = "deja_publiee"  # une exécution tardive ne remplace pas l'édition de 7 h
    else:
        publier(edition.date, dossier)
        statut = "publiee"
        publiee_le = horloge().isoformat()
    fin = time.monotonic()

    rapport = {
        "evenement": "livraison_edition",
        "statut": statut,
        "date": edition.date.isoformat(),
        "run_id": edition.couverture.run_id,
        "version_modele": edition.couverture.version_modele,
        "genere_le": edition.couverture.genere_le.isoformat(),
        "termine_le": termine_le.isoformat(),
        "publiee_le": publiee_le,
        "duree_s": round(fin - debut, 2),
        "durees": {
            "generation": round(t_generation - debut, 2),
            "controles": round(t_controles - t_generation, 2),
            "publication": round(fin - t_controles, 2),
        },
        "nb_articles_fenetre": edition.couverture.nb_articles,
        "nb_sources": edition.couverture.nb_sources_pqn + edition.couverture.nb_sources_pqr,
        "nb_themes": len(edition.themes),
        "nb_articles_affiches": edition.nb_articles_affiches,
        "themes_ecartes": list(edition.themes_ecartes),
        "refus": [r.nom for r in refus],
        "ignores": [r.nom for r in resultats if r.ignore],
        "controles": [asdict(r) for r in resultats],
    }
    tracer(rapport, dossier, edition.date)
    rapport["texte"] = resume(resultats)
    return rapport


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Génère, contrôle et publie l'édition du jour.")
    parser.add_argument("--dossier", type=Path, default=None, help="défaut : EDITIONS_DIR")
    parser.add_argument("--publier", action="store_true", help="publier si les contrôles passent")
    parser.add_argument("--hors-horaire", action="store_true",
                        help="exécution manuelle : l'heure limite ne bloque pas")
    args = parser.parse_args(argv)

    from gazette.db import connexion
    from gazette.journal import journaliser

    dossier = args.dossier or dossier_editions()
    cfg = charger_config()
    with connexion() as conn:
        rapport = livrer(
            lambda: generer(conn, fraicheur_heures=cfg["fraicheur_heures"]),
            dossier,
            cfg,
            ignorer={"heure_limite"} if args.hors_horaire else (),
            publier_si_ok=args.publier,
        )
    print(rapport.pop("texte"))
    journaliser({k: v for k, v in rapport.items() if k != "controles"})
    return 2 if rapport["statut"] == "refusee" else 0


if __name__ == "__main__":
    sys.exit(main())
