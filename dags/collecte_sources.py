"""DAG toutes les 30 min : une tache de collecte par source (dynamic task mapping),
puis le nettoyage, les controles de qualite (TD 4) et le clustering thematique (TD 5).

L'etat de chaque source (statut, echecs, ETag...) vit dans la table `sources`.
Chaque tache ecrit une ligne de journal JSON ; `finaliser` ecrit le resume du passage.
`nettoyer` alimente articles_propres / rejets ; `controler` verifie les faits sur les
donnees, ecrit le rapport du jour et les metriques, et alerte (la tache echoue) si un fait
est faux ; `regrouper_themes` vectorise et regroupe les articles propres par themes avec la
version du modele en service (lue dans le registre) et la candidate s'il y en a une ;
`evaluer_modele` evalue chaque run (seuils, derive), promeut ou recale la candidate et ne
publie dans `themes` que les runs qui passent (TD 6).
"""

from __future__ import annotations

from datetime import datetime, timezone

from airflow.sdk import DAG, task

from gazette.catalogue import charger_sources, enregistrer_passage, synchroniser
from gazette.controles import controler as controler_qualite
from gazette.cycle import evaluer_et_decider, regrouper_versions
from gazette.db import connexion
from gazette.journal import journaliser, ligne_source, resume_passage
from gazette.migrations import appliquer
from gazette.qualite import passer
from gazette.sources import collecter_source, lire_sources
from gazette.stockage import (
    dossier_etat,
    ecrire_rapport,
    purger_anciens,
    racine_brut,
    traiter_resultat,
)

with DAG(
    dag_id="collecte_sources",
    schedule="*/30 * * * *",
    start_date=datetime(2026, 11, 16),
    catchup=False,
    max_active_runs=1,
    tags=["gazette"],
):

    @task
    def lister_sources() -> list[dict]:
        """Migrations, synchro de sources.csv, puis sources a collecter avec leur ETag."""
        with connexion(autocommit=True) as conn:
            appliquer(conn)
            synchroniser(conn, lire_sources(seulement_actives=False))
            return charger_sources(conn)

    @task
    def collecter(source: dict) -> dict:
        # Une source en panne n'echoue pas la tache : son etat est enregistre.
        resultat = collecter_source(source)
        maintenant = datetime.now(timezone.utc)
        bilan = traiter_resultat(resultat, racine_brut(), dossier_etat(), maintenant)
        with connexion(autocommit=True) as conn:
            enregistrer_passage(conn, resultat, bilan["statut"], bilan["erreur"], maintenant)
        journaliser(ligne_source(resultat, bilan))
        return bilan

    @task
    def finaliser(bilans) -> None:
        bilans = list(bilans)  # les valeurs d'une tache mappee arrivent en proxy paresseux
        ecrire_rapport(dossier_etat(), lire_sources(seulement_actives=False))
        purges = purger_anciens(racine_brut(), datetime.now(timezone.utc))
        journaliser({**resume_passage(bilans), "dossiers_purges": purges})

    @task
    def nettoyer() -> int:
        """Brut -> normalisation -> regles -> articles_propres / rejets. Renvoie le passage."""
        with connexion(autocommit=True) as conn:
            bilan = passer(conn, racine_brut())
        journaliser(bilan)
        return bilan["passage_id"]

    @task
    def controler(passage_id: int) -> None:
        """Faits sur les donnees, rapport du jour, metriques ; echoue (rouge) si un fait est faux."""
        with connexion(autocommit=True) as conn:
            resultat = controler_qualite(conn, passage_id)
        if not resultat["ok"]:
            raise ValueError(
                f"controles en echec : {resultat['echecs']} (alerte : {resultat['alerte']})"
            )

    @task
    def regrouper_themes() -> list[dict]:
        """Synchronise le registre, regroupe avec la version en service (et la candidate)."""
        with connexion() as conn:
            bilan = regrouper_versions(conn)
        journaliser({"evenement": "clustering", **bilan})
        return bilan["runs"]

    @task
    def evaluer_modele(runs: list[dict]) -> dict:
        """Seuils + derive -> verdict sur chaque run ; promotion ; publication des themes."""
        with connexion() as conn:
            bilan = evaluer_et_decider(conn, runs)
        journaliser({"evenement": "evaluation_modele", **bilan})
        return bilan

    passage = nettoyer()
    finaliser(collecter.expand(source=lister_sources())) >> passage
    runs = regrouper_themes()
    controler(passage) >> runs
    evaluer_modele(runs)