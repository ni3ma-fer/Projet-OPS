"""Journaux structures : une ligne JSON par evenement, avec l'identifiant du passage.

``passage`` est l'identifiant du run Airflow : il suit une execution de bout en bout.
Si JOURNAUX_DIR est defini, les lignes sont aussi regroupees dans un fichier par jour
(14 jours gardes) : un seul endroit ou chercher, quelle que soit la tache.
"""

from __future__ import annotations

import json
import os
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gazette.sources import Resultat

JOURS_GARDES = 14
_PROCESSUS = uuid.uuid4().hex[:8]  # hors Airflow : un identifiant par commande lancee


def ligne_source(resultat: Resultat, bilan: dict) -> dict:
    """Une ligne de journal pour une source : recus, ecrits, ignores, duree."""
    recus, ecrits = bilan["lus"], bilan["nouveaux"]
    return {
        "evenement": "source_collectee",
        "source": resultat.slug,
        "statut": bilan["statut"],
        "code_http": resultat.code_http,
        "tentatives": resultat.tentatives,
        "recus": recus,
        "ecrits": ecrits,
        "ignores": recus - ecrits,
        "duree_s": resultat.duree_s,
        "erreur": bilan["erreur"],
    }


def resume_passage(bilans: list[dict]) -> dict:
    """Compteurs d'un passage complet."""
    recus = sum(b["lus"] for b in bilans)
    ecrits = sum(b["nouveaux"] for b in bilans)
    return {
        "evenement": "passage_termine",
        "sources": len(bilans),
        "par_statut": dict(Counter(b["statut"] for b in bilans)),
        "recus": recus,
        "ecrits": ecrits,
        "ignores": recus - ecrits,
    }


def journaliser(ligne: dict) -> None:
    """Ecrit la ligne en JSON sur la sortie standard et, si demande, dans le journal du jour."""
    maintenant = datetime.now(timezone.utc)
    passage = os.getenv("AIRFLOW_CTX_DAG_RUN_ID") or f"manuel-{_PROCESSUS}"
    texte = json.dumps({"horodatage": maintenant.isoformat(), "passage": passage, **ligne})
    print(texte, flush=True)
    dossier = os.getenv("JOURNAUX_DIR")
    if dossier:
        _centraliser(Path(dossier), texte, maintenant)


def _centraliser(dossier: Path, texte: str, maintenant: datetime) -> None:
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        with (dossier / f"{maintenant.date().isoformat()}.jsonl").open("a", encoding="utf-8") as f:
            f.write(texte + "\n")
        limite = (maintenant - timedelta(days=JOURS_GARDES)).date().isoformat()
        for ancien in dossier.glob("????-??-??.jsonl"):
            if ancien.stem < limite:
                ancien.unlink(missing_ok=True)
    except OSError as erreur:  # un journal illisible ne doit pas arreter la collecte
        print(json.dumps({"evenement": "journal_erreur", "erreur": str(erreur)[:200]}), flush=True)
