"""Cycle MLOps du regroupement, lancé par le DAG après les contrôles de qualité (TD 6).

1. ``regrouper_versions`` : synchronise le registre avec config/clustering.yaml (une nouvelle
   version y entre comme candidate), puis regroupe avec la version en service — paramètres
   lus dans le registre — et, s'il y en a une, avec la candidate.
2. ``evaluer_et_decider`` : évalue chaque run (seuils, dérive), enregistre le verdict, puis :
   * candidate acceptée -> promue en production, ses thèmes sont publiés ;
   * candidate recalée  -> statut recalee, la version en service continue ;
   * run de la version en service recalé -> rien n'est publié, les thèmes d'avant restent ;
   * verdict recalé ou revue -> alerte (mail / webhook du TD 4).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from gazette import registre
from gazette.clustering import charger_config, publier_themes, regrouper_et_tracer
from gazette.evaluation import charger_config_evaluation, evaluer_run, resume_texte


def regrouper_versions(
    conn,
    maintenant: datetime | None = None,
    cfg_fichier: dict[str, Any] | None = None,
    **options: Any,
) -> dict[str, Any]:
    """Synchronise le registre et lance un run par version à évaluer (production, candidate)."""
    now = maintenant or datetime.now(timezone.utc)
    cfg_fichier = cfg_fichier or charger_config()
    synchro = registre.synchroniser(conn, cfg_fichier)
    runs = []
    for role, version in (
        ("production", registre.version_en_service(conn)),
        ("candidat", registre.candidat(conn)),
    ):
        if version is None:
            continue
        bilan = regrouper_et_tracer(
            conn, config=version["parametres"], maintenant=now, version=version["version"],
            **options,
        )
        runs.append({"role": role, "version": version["version"], "run_id": bilan["run_id"],
                     "nb_themes": bilan["nb_themes"]})
    return {"synchro": synchro, "runs": runs}


def evaluer_et_decider(conn, runs: list[dict[str, Any]], cfg_eval: dict | None = None) -> dict:
    """Évalue les runs, promeut ou recale la candidate, publie les thèmes du run retenu."""
    cfg_eval = cfg_eval or charger_config_evaluation()
    resultats = {r["role"]: {**r, **evaluer_run(conn, r["run_id"], cfg_eval)} for r in runs}
    decisions = []
    publie = None

    cand = resultats.get("candidat")
    if cand:
        if cand["verdict"] == "accepte":
            registre.promouvoir(
                conn, cand["version"], par_qui="pipeline (après merge)",
                motif=f"run {cand['run_id']} accepté", run_id=cand["run_id"],
            )
            decisions.append(f"version {cand['version']} promue en production")
            publie = cand
        elif cand["verdict"] == "recale" and "nb_articles" in cand["echecs"]:
            # Pas assez d'articles (base neuve, collecte arrêtée) : le modèle n'est pas en
            # cause. La recaler serait définitif et plus aucun thème ne serait publié.
            decisions.append(f"version {cand['version']} reste candidate : pas assez d'articles")
        elif cand["verdict"] == "recale":
            registre.recaler(conn, cand["version"], "pipeline",
                             f"run recalé : {', '.join(cand['echecs'])}", cand["run_id"])
            decisions.append(f"version {cand['version']} recalée ({', '.join(cand['echecs'])})")
        else:
            decisions.append(f"version {cand['version']} reste candidate : revue humaine demandée")

    prod = resultats.get("production")
    if publie is None and prod:
        if prod["verdict"] == "recale":
            decisions.append("run de la version en service recalé : thèmes en base inchangés")
        else:
            publie = prod

    nb_publies = publier_themes(conn, publie["run_id"]) if publie else 0

    # Anti-spam : on n'alerte que si le verdict change pour cette version (le DAG tourne
    # toutes les 30 min, un même « recalé » ne doit pas envoyer 48 mails par jour).
    alertes = [
        r for r in resultats.values()
        if r["verdict"] in ("recale", "revue")
        and _verdict_precedent(conn, r["version"], r["run_id"]) != r["verdict"]
    ]
    canaux: list[str] = []
    if alertes:
        canaux = _alerter(alertes, decisions)

    return {
        "runs": [{k: r[k] for k in ("role", "version", "run_id", "verdict", "echecs")}
                 | {"derive": r["derive"]["alertes"]} for r in resultats.values()],
        "decisions": decisions,
        "run_publie": publie["run_id"] if publie else None,
        "themes_publies": nb_publies,
        "alerte": canaux,
    }


def _verdict_precedent(conn, version: str, run_id: str) -> str | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT verdict FROM runs_clustering
            WHERE version_modele = %s AND run_id <> %s AND verdict IS NOT NULL
            ORDER BY execute_le DESC LIMIT 1
            """,
            (version, run_id),
        )
        ligne = cur.fetchone()
    return ligne[0] if ligne else None


def _alerter(alertes: list[dict], decisions: list[str]) -> list[str]:
    from gazette.controles import envoyer_alerte

    lignes = ["🚨 Gazette : évaluation du regroupement"]
    for r in alertes:
        lignes += ["", f"version {r['version']} ({r['role']}), run {r['run_id']}", resume_texte(r)]
    lignes += ["", *decisions, "", "Voir docs/mlops.md (registre, retour arrière)."]
    try:
        return envoyer_alerte("\n".join(lignes))
    except OSError as exc:  # une alerte qui échoue ne doit pas casser le pipeline
        return [f"échec : {exc}"]


def executer_cycle(conn, maintenant: datetime | None = None, **options: Any) -> dict[str, Any]:
    regroupement = regrouper_versions(conn, maintenant, **options)
    return {"synchro": regroupement["synchro"],
            **evaluer_et_decider(conn, regroupement["runs"])}
