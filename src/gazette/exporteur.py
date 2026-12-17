"""Endpoint /metrics de la gazette (TD 8), lu par Prometheus.

Trois origines : la base métier (sources, rejets, modèle, conformité), la base d'Airflow
(durée des tâches) et les fichiers de data/ (publication, brut, edition.prom, qualite.prom).
Si une base ne répond pas, la page est quand même servie avec ``..._up 0`` : c'est ce qui
permet d'alerter sur la panne.

    python -m gazette.exporteur            (port 8000, ou PORT)
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, time, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import perf_counter

from gazette.edition import fuseau_paris

HEURE_LIMITE = time(7, 30)  # SLO : édition publiée avant 7 h 30 (Paris)
RETENTION_BRUT_H = 48
MARGE_PURGE_H = 1  # la purge passe toutes les 30 min
LONGUEUR_EXTRAIT_MAX = 300
VOLUME_MIN_TAUX = 5  # en dessous, un taux de rejet n'est pas significatif


class Metriques:
    """Accumule les mesures puis les rend au format texte Prometheus (jauges)."""

    def __init__(self) -> None:
        self._series: dict[str, tuple[str, list[str]]] = {}

    def ajouter(self, nom: str, aide: str, valeur, **etiquettes) -> None:
        if valeur is None:
            return
        paires = ",".join(f'{k}="{_echapper(v)}"' for k, v in etiquettes.items())
        cible = f"{nom}{{{paires}}}" if paires else nom
        self._series.setdefault(nom, (aide, []))[1].append(f"{cible} {_nombre(valeur)}")

    def texte(self) -> str:
        lignes = []
        for nom, (aide, series) in self._series.items():
            lignes += [f"# HELP {nom} {aide}", f"# TYPE {nom} gauge", *series]
        return "\n".join(lignes) + "\n" if lignes else ""


def _echapper(valeur) -> str:
    return str(valeur).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _nombre(valeur) -> str:
    nombre = float(valeur)
    return str(int(nombre)) if nombre.is_integer() else repr(nombre)


# ---- Fichiers de data/ ----
def publication(m: Metriques, editions: Path, maintenant: datetime) -> None:
    local = maintenant.astimezone(fuseau_paris())
    parue = (editions / f"{local.date().isoformat()}.html").exists()
    m.ajouter("gazette_publication_aujourdhui", "1 si l'édition du jour est publiée", int(parue))
    m.ajouter("gazette_publication_en_retard", "1 après 7 h 30 sans édition du jour",
              int(not parue and local.time() >= HEURE_LIMITE))
    archives = sorted(editions.glob("????-??-??.html"))
    if not archives:
        return
    derniere = archives[-1]
    m.ajouter("gazette_publication_derniere_timestamp_seconds", "Heure de la dernière publication",
              int(derniere.stat().st_mtime))
    trace = editions / "controles" / f"{derniere.stem}.json"
    if not trace.exists():
        return
    rapport = json.loads(trace.read_text(encoding="utf-8"))
    if rapport.get("statut") != "publiee":
        return
    for controle in rapport.get("controles", []):
        if controle["nom"] == "fraicheur":
            m.ajouter("gazette_publication_age_max_article_heures",
                      "Âge du plus vieil article de la dernière édition", controle["valeur"])


def conformite_brut(m: Metriques, brut: Path, maintenant: datetime) -> None:
    limite = maintenant - timedelta(hours=RETENTION_BRUT_H + MARGE_PURGE_H)
    en_trop = 0
    for dossier in brut.glob("dt=*"):
        debut = datetime.strptime(dossier.name[3:], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if debut < limite:
            for fichier in dossier.glob("*.jsonl"):
                with fichier.open("rb") as f:
                    en_trop += sum(1 for _ in f)
    m.ajouter("gazette_conformite_bruts_hors_retention",
              "Items bruts au-delà de la rétention de 48 h", en_trop)


def slo_publication(m: Metriques, editions: Path, maintenant: datetime) -> None:
    """Part des jours des 30 derniers où l'édition était en ligne avant 7 h 30."""
    zone = fuseau_paris()
    local = maintenant.astimezone(zone)
    archives = {a.stem: a for a in editions.glob("????-??-??.html")}
    if not archives:
        return
    jour = max(date.fromisoformat(min(archives)), local.date() - timedelta(days=29))
    mesures = tenus = 0
    while jour <= local.date():
        limite = datetime.combine(jour, HEURE_LIMITE, tzinfo=zone)
        archive = archives.get(jour.isoformat())
        a_temps = archive is not None and archive.stat().st_mtime <= limite.timestamp()
        if a_temps or maintenant >= limite:  # avant 7 h 30, le jour n'est pas encore jugé
            mesures += 1
            tenus += a_temps
        jour += timedelta(days=1)
    m.ajouter("gazette_slo_publication_jours", "Jours mesurés pour le SLO de publication", mesures)
    if mesures:
        m.ajouter("gazette_slo_publication_part", "Part des jours publiés avant 7 h 30",
                  round(tenus / mesures, 3))


# ---- Base métier ----
def base_metier(m: Metriques, conn) -> None:
    def lire(requete: str):
        with conn.cursor() as cur:
            cur.execute(requete)
            return cur.fetchall()

    m.ajouter("gazette_base_taille_octets", "Taille de la base métier",
              lire("SELECT pg_database_size(current_database())")[0][0])

    for nom, genre, statut, echecs, reussite in lire(
        "SELECT nom, type, statut, echecs_consecutifs, EXTRACT(EPOCH FROM derniere_reussite) "
        "FROM sources WHERE actif ORDER BY nom"
    ):
        m.ajouter("gazette_source_echecs_consecutifs", "Passages en échec de suite", echecs,
                  source=nom, type=genre)
        m.ajouter("gazette_source_en_sommeil", "1 si la source est en sommeil",
                  int(statut == "sommeil"), source=nom, type=genre)
        m.ajouter("gazette_source_derniere_reussite_timestamp_seconds",
                  "Dernière collecte réussie de la source",
                  None if reussite is None else int(reussite), source=nom, type=genre)

    reussite = lire("SELECT EXTRACT(EPOCH FROM max(derniere_reussite)) FROM sources")[0][0]
    m.ajouter("gazette_collecte_derniere_reussite_timestamp_seconds",
              "Dernière collecte réussie, toutes sources confondues",
              0 if reussite is None else int(reussite))

    gardes = dict(lire(
        "SELECT source, count(*) FROM articles_propres "
        "WHERE nettoye_le > now() - interval '24 hours' GROUP BY source"))
    rejets: dict[str, int] = {}
    regles: dict[str, int] = {}
    hors_doublons: dict[str, int] = {}
    for source, regle, n in lire(
        "SELECT source, regle, count(*) FROM rejets "
        "WHERE rejete_le > now() - interval '24 hours' GROUP BY source, regle"
    ):
        rejets[source] = rejets.get(source, 0) + n
        regles[regle] = regles.get(regle, 0) + n
        if "doublon" not in regle:
            hors_doublons[source] = hors_doublons.get(source, 0) + n
    for source in sorted(set(gardes) | set(rejets)):
        garde, rejet = gardes.get(source, 0), rejets.get(source, 0)
        m.ajouter("gazette_source_articles_24h", "Articles gardés en 24 h", garde, source=source)
        m.ajouter("gazette_source_taux_rejet", "Part des articles rejetés en 24 h",
                  round(rejet / (garde + rejet), 3), source=source)
        defauts = hors_doublons.get(source, 0)
        if garde + defauts >= VOLUME_MIN_TAUX:
            m.ajouter("gazette_source_taux_rejet_hors_doublons",
                      "Part rejetée en 24 h, doublons exclus",
                      round(defauts / (garde + defauts), 3), source=source)
    for regle, n in sorted(regles.items()):
        m.ajouter("gazette_rejets_24h", "Rejets en 24 h par règle", n, regle=regle)

    run = lire("SELECT silhouette, part_bruit, nb_themes, nb_articles, verdict "
               "FROM runs_clustering ORDER BY execute_le DESC LIMIT 1")
    if run:
        silhouette, bruit, themes, articles, verdict = run[0]
        m.ajouter("gazette_modele_silhouette", "Silhouette du dernier run", silhouette)
        m.ajouter("gazette_modele_part_bruit", "Part de bruit du dernier run", bruit)
        m.ajouter("gazette_modele_nb_themes", "Sujets trouvés au dernier run", themes)
        m.ajouter("gazette_modele_nb_articles", "Articles du dernier run", articles)
        for v in ("accepte", "recale", "revue"):
            m.ajouter("gazette_modele_verdict", "Verdict du dernier run", int(verdict == v),
                      verdict=v)
    for (version,) in lire("SELECT version FROM version_en_service"):
        m.ajouter("gazette_modele_version_info", "Version du modèle en service", 1,
                  version=version)

    m.ajouter("gazette_conformite_extraits_trop_longs",
              "Extraits plus longs que la limite de 300 caractères",
              lire("SELECT count(*) FROM articles_propres "
                   f"WHERE char_length(extrait) > {LONGUEUR_EXTRAIT_MAX}")[0][0])


# ---- Base d'Airflow : durée de la dernière exécution de chaque tâche ----
def durees_taches(m: Metriques, conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT ON (dag_id, task_id) dag_id, task_id, duration FROM task_instance "
            "WHERE duration IS NOT NULL AND state IN ('success', 'failed') "
            "ORDER BY dag_id, task_id, end_date DESC")
        for dag, tache, duree in cur.fetchall():
            m.ajouter("gazette_etape_duree_secondes", "Durée de la dernière exécution",
                      round(duree, 2), dag=dag, etape=tache)
        cur.execute("SELECT EXTRACT(EPOCH FROM max(latest_heartbeat)) FROM job "
                    "WHERE job_type = 'SchedulerJob'")
        for (battement,) in cur.fetchall():
            m.ajouter("gazette_ordonnanceur_dernier_signe_timestamp_seconds",
                      "Dernier signe de vie de l'ordonnanceur Airflow",
                      None if battement is None else int(battement))


def _depuis_base(m: Metriques, nom_up: str, ouvrir, remplir) -> None:
    partiel = Metriques()
    try:
        with ouvrir() as conn:
            remplir(partiel, conn)
        up = 1
    except Exception as erreur:  # noqa: BLE001 - base coupée, table absente : la page doit rester servie
        print(json.dumps({"evenement": "metriques_erreur", "origine": nom_up,
                          "erreur": str(erreur)[:200]}), flush=True)
        up = 0
    m.ajouter(nom_up, "1 si la base répond", up)
    if up:
        m._series.update(partiel._series)


def _ouvrir(variable: str):
    def ouvrir():
        from gazette.db import connexion

        return connexion(os.environ[variable], autocommit=True)

    return ouvrir


def page(data: Path, maintenant: datetime, ouvrir=None, ouvrir_airflow=None) -> str:
    m = Metriques()
    debut = perf_counter()
    _depuis_base(m, "gazette_base_up", ouvrir or _ouvrir("DATABASE_URL"), base_metier)
    m.ajouter("gazette_base_requetes_duree_secondes", "Connexion et requêtes de supervision",
              round(perf_counter() - debut, 4))
    m.ajouter("gazette_cout_euros", "Coût des crédits cloud consommés",
              float(os.getenv("COUT_CLOUD_EUROS") or 0))
    _depuis_base(m, "gazette_airflow_base_up",
                 ouvrir_airflow or _ouvrir("AIRFLOW_DB_URL"), durees_taches)
    lisibles = True
    ajouts = []

    def depuis_fichiers(lire) -> None:
        nonlocal lisibles
        try:
            lire()
        except (OSError, ValueError, KeyError) as erreur:
            lisibles = False
            print(json.dumps({"evenement": "metriques_erreur", "origine": "fichiers",
                              "erreur": str(erreur)[:200]}), flush=True)

    depuis_fichiers(lambda: publication(m, data / "editions", maintenant))
    depuis_fichiers(lambda: slo_publication(m, data / "editions", maintenant))
    depuis_fichiers(lambda: conformite_brut(m, data / "raw" / "articles_bruts", maintenant))
    for nom in ("metriques/edition.prom", "metriques/qualite.prom", "sauvegardes/sauvegarde.prom",
                "securite/securite.prom"):
        fichier = data / nom
        if fichier.exists():
            depuis_fichiers(
                lambda f=fichier: ajouts.append(f.read_text(encoding="utf-8").rstrip("\n") + "\n"))
    m.ajouter("gazette_fichiers_up", "1 si les fichiers de data/ sont lisibles", int(lisibles))
    return m.texte() + "".join(ajouts)


class Gestionnaire(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/metrics":
            self.send_error(404)
            return
        corps = page(Path(os.getenv("DATA_DIR", "data")), datetime.now(timezone.utc)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args) -> None:  # une ligne par scrape : trop bavard
        pass


def main() -> None:
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "8000"))), Gestionnaire).serve_forever()


if __name__ == "__main__":
    main()
