# infra/ : l'infrastructure de la gazette, en code

Règle : **rien n'existe qui ne soit dans le dépôt**. Un geste manuel qui reste est écrit ici, avec sa raison.

## Un outil par couche

| Couche | Outil | Où |
|---|---|---|
| Conteneurs, réseau, volumes, ports, limites | Docker Compose | `docker-compose.yml` |
| Images | Dockerfile, GitHub Actions | `Dockerfile`, `infra/airflow/Dockerfile`, `.github/workflows/` |
| Base : tables, rôles, base d'Airflow | migrations SQL, `psql` | `src/gazette/migrations/`, `infra/postgres/` |
| Ordonnancement | DAG Airflow | `dags/` |
| Métriques et règles d'alerte | Prometheus | `infra/prometheus/` |
| Envoi des alertes | Alertmanager | `infra/alertmanager/` |
| Tableau de bord et sources de données | provisioning Grafana (JSON, YAML) | `infra/grafana/` |
| Sauvegarde et test de restauration | scripts shell | `infra/sauvegarde/` |
| Réglages métier | YAML, CSV | `config/`, `sources.csv` |
| Ressources chez l'hébergeur (Azure) | aucune ressource créée à ce jour | voir `docs/infra.md` |

## Ce qui a été fait à la main (revue du TD 9)

| Geste | Traitement prévu | État |
|---|---|---|
| Créer `.env` et choisir les mots de passe | script qui génère des mots de passe aléatoires | à faire |
| Changer un mot de passe de base déjà créée | script de rotation (`.env` seul ne suffit pas : le volume garde l'ancien) | à faire |
| `grafana cli admin reset-admin-password` | repris par le script de rotation | à faire |
| `chmod` sur `data/` (deux conteneurs, deux uid) | droits posés au déploiement par un service | à faire |
| `docker compose up --build`, avec ou sans supervision | `bin/deploy` | à faire |
| `docker compose restart prometheus` après un changement de règles | `bin/deploy` recharge la configuration | à faire |
| Droits Actions et protection de `main` sur GitHub | à décrire (Terraform, fournisseur GitHub) ou à documenter ; nécessite le propriétaire du dépôt | à décider |
| Mot de passe d'application Gmail | reste manuel (compte Google) : procédure dans `docs/deploiement.md` | à documenter |
| Crédit Azure for Students | reste manuel (vérification d'identité étudiante) | assumé |
| Relancer une édition ou une collecte après incident | reste manuel : `docs/runbook.md` | assumé |

## Ce qui bloque une reconstruction ou une copie

| Constat | Effet |
|---|---|
| `container_name` et ports fixes dans `docker-compose.yml` | impossible de monter une copie à côté de l'environnement en service sur la même machine |
| `SIMPLE_AUTH_MANAGER_ALL_ADMINS: "True"` écrit en dur | différence dev/prod qui n'est pas une variable |
| Images `gazette:dev` construites sur place | la prod ne peut pas choisir une image publiée par la CI |
| `POSTGRES_PASSWORD` et `AIRFLOW_DB_PASSWORD` : valeurs présentes dans l'historique git (dépôt public) | secrets à changer |
