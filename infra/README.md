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
| Créer `.env` et choisir les mots de passe | `bin/secrets init` | fait |
| Changer un mot de passe de base déjà créée | `bin/secrets rotation` | fait |
| `grafana cli admin reset-admin-password` | repris par `bin/secrets rotation` | fait |
| `chmod` sur `data/` (deux conteneurs, deux uid) | un seul utilisateur et le service `droits` | fait |
| `docker compose up --build`, avec ou sans supervision | `bin/deploy` | fait |
| `docker compose restart prometheus` après un changement de règles | `bin/deploy` recrée Prometheus, Alertmanager et Grafana | fait |
| Protection de `main` sur GitHub | `infra/github/` ; à appliquer par le propriétaire du dépôt | code écrit, pas appliqué |
| Droits d'écriture des Actions | déjà dans `.github/workflows/ci.yml` (`permissions`) : aucun réglage à la main | fait |
| Mot de passe d'application Gmail | reste manuel (compte Google) : procédure dans `docs/deploiement.md` | à documenter |
| Crédit Azure for Students | reste manuel (vérification d'identité étudiante) | assumé |
| Relancer une édition ou une collecte après incident | reste manuel : `docs/runbook.md` | assumé |

## Ce qui bloque une reconstruction ou une copie

| Constat | Effet |
|---|---|
| `container_name` et ports fixes | réglé : `GAZETTE_PREFIXE` et `PORT_*` |
| connexion Airflow désactivée en dur | réglé : `AIRFLOW_SANS_LOGIN` |
| images construites sur place | réglé : `GAZETTE_IMAGE` et `GAZETTE_AIRFLOW_IMAGE` (pas encore testé : aucune image publiée) |
| `POSTGRES_PASSWORD` et `AIRFLOW_DB_PASSWORD` publiés dans l'historique git | réglé le 11/12 par rotation (`docs/exploitation.md`) |

## Vérifier la dérive

`bash bin/derive` compare ce qui tourne à ce qui est décrit. Fréquence et responsable : `docs/exploitation.md`.

