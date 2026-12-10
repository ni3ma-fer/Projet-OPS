"""DAG de 7 h (TD 7) : l'enchaînement qui publie l'édition du jour, sans geste humain.

    regroupement_evalue -> livrer_edition -> metriques
                                         -> edition_livree

* ``regroupement_evalue`` : le DAG ``collecte_sources`` regroupe et évalue toutes les 30 min ;
  ici on vérifie que le dernier regroupement est récent et accepté, sinon on le refait.
* ``livrer_edition`` : génère l'édition, applique les contrôles en sortie, publie si tout
  passe. Une édition refusée fait échouer cette tâche (rouge) et laisse sa trace dans
  ``controles/AAAA-MM-JJ.json`` ; la page de la veille reste en ligne.
* ``metriques`` : écrit data/metriques/edition.prom (durée de chaque étape, volumes, heure
  de publication), même si l'édition a été refusée.
* ``edition_livree`` : tâche témoin. L'état d'un run Airflow vient de ses tâches finales ;
  sans elle, ``metriques`` (toujours exécutée) marquerait le run réussi après un refus.

Logique dans src/gazette/matin.py et livraison.py (testée sans Airflow).
"""

from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from airflow.sdk import DAG, task

from gazette.controles_sortie import charger_config
from gazette.db import connexion
from gazette.edition import dossier_editions, generer
from gazette.journal import journaliser
from gazette.livraison import livrer
from gazette.matin import jour_paris, metriques_du_matin, preparer_regroupement

PARIS = ZoneInfo("Europe/Paris")

with DAG(
    dag_id="edition_du_matin",
    schedule="0 7 * * *",  # 7 h, heure de Paris (le fuseau est celui de start_date)
    start_date=datetime(2026, 12, 1, tzinfo=PARIS),
    catchup=False,
    max_active_runs=1,
    tags=["gazette"],
):

    @task
    def regroupement_evalue() -> dict:
        """Réutilise le regroupement récent et accepté de la collecte, sinon le refait."""
        with connexion() as conn:
            bilan = preparer_regroupement(conn)
        journaliser(bilan)
        return bilan

    @task
    def livrer_edition(regroupement: dict) -> dict:
        """Génère, contrôle, publie. Échoue (rouge) si un contrôle bloquant est en échec."""
        cfg = charger_config()
        # rôle en lecture seule : l'édition ne peut rien modifier en base
        with connexion(os.getenv("DATABASE_URL_LECTURE")) as conn:
            rapport = livrer(
                lambda: generer(conn, fraicheur_heures=cfg["fraicheur_heures"]),
                dossier_editions(),
                cfg,
            )
        texte = rapport.pop("texte")
        journaliser({k: v for k, v in rapport.items() if k != "controles"})
        if rapport["statut"] == "refusee":
            raise ValueError(f"édition refusée par les contrôles : {rapport['refus']}\n{texte}")
        return {"statut": rapport["statut"], "run_id": rapport["run_id"]}

    @task(trigger_rule="all_done")
    def metriques(regroupement: dict | None = None) -> str:
        """Métriques du matin ; tourne aussi quand l'édition est refusée."""
        chemin = metriques_du_matin(regroupement, dossier_editions(), jour_paris())
        return str(chemin)

    @task
    def edition_livree() -> None:
        """Ne s'exécute que si la livraison a réussi : sinon le run est en échec."""

    regroupement = regroupement_evalue()
    livraison = livrer_edition(regroupement)
    livraison >> [metriques(regroupement), edition_livree()]
