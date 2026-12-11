# Déployer la gazette

Ce guide suppose que vous ne connaissez pas le projet. Résultat attendu : une gazette qui collecte la presse toutes les 30 minutes et publie une édition à 7 h.

## Ce qu'il faut sur la machine

- **Git** (sous Windows : Git for Windows, qui fournit Git Bash et `openssl`).
- **Docker Desktop** (ou Docker Engine avec Compose v2), lancé, avec au moins **8 Go de mémoire** pour Docker.
- Une connexion Internet : images, bibliothèques, modèle de regroupement et flux de presse. Plusieurs Go de téléchargement la première fois.
- Les ports 3000, 5432, 8000, 8080, 9090 et 9093 libres.

## Installer

Dans Git Bash (ou un terminal Linux ou macOS) :

```bash
git clone https://github.com/ni3ma-fer/Projet-OPS.git
cd Projet-OPS
bash bin/deploy prod
```

Tant que la branche du TD 9 n'est pas fusionnée : ajouter `git switch feat/td9-iac` avant `bash bin/deploy prod`.

La commande crée les mots de passe, construit les images, démarre les services, attend qu'ils soient prêts, lance la première collecte et publie une première édition. Elle affiche sa durée à la fin.

## Vérifier

| Quoi | Comment |
|---|---|
| L'édition | ouvrir `data/editions/index.html` |
| L'ordonnancement | http://localhost:8080, compte `admin`, mot de passe `AIRFLOW_ADMIN_PASSWORD` dans `.env` |
| La supervision | http://localhost:3000, compte `admin`, mot de passe `GRAFANA_ADMIN_PASSWORD` dans `.env` |
| Les services | `docker compose --profile monitoring ps -a` : `airflow` et `postgres` en `healthy`, aucun `Exited` avec un code autre que 0 |

À la première installation, Airflow lance aussi le créneau de 7 h manqué, alors que la base est encore vide : un run `edition_du_matin` en rouge à cette heure-là est normal.

## Temps de reconstruction mesurés

De `bash bin/deploy prod` sur un clone neuf jusqu'à la première édition publiée (volumes vides, aucun `.env`).

| Date | Machine | Total | Images | Services et Airflow | Collecte, modèle, édition | Remarque |
|---|---|---|---|---|---|---|
| 11/12/2026 | poste d'Ervin (auteur) | **7 min 44 s** | 244 s | 98 s | 119 s | images de base déjà en cache : temps optimiste ; 654 articles, 23 sources, 15 thèmes |
| _à faire_ | poste d'un membre qui n'a pas écrit le script | | | | | seul avec ce guide |

Le premier essai (11/12) a échoué après 428 s : sur une base vide, la version du modèle était recalée définitivement. Corrigé dans `gazette.cycle` (voir `tests/test_cycle.py`).

## Recevoir les alertes (facultatif)

Sans réglage, aucun mail ne part. Remplir `ALERTE_SMTP_HOST`, `ALERTE_SMTP_USER`, `ALERTE_SMTP_PASSWORD` (mot de passe d'application) et `ALERTE_MAIL_TO` dans `.env`, puis relancer `bash bin/deploy`. Voir `.env.example`.

## Dev et prod

Mêmes fichiers, seules des variables de `.env` changent : `GAZETTE_ENV`, `AIRFLOW_SANS_LOGIN`, et au besoin les images, le préfixe et les ports (voir `.env.example`).

## Au quotidien

| Besoin | Commande |
|---|---|
| Mettre à jour après un `git pull` | `bash bin/deploy` |
| Arrêter sans perdre les données | `docker compose --profile monitoring stop` |
| Redémarrer | `bash bin/deploy` |
| Changer les mots de passe | `bash bin/secrets rotation` |
| Tout supprimer, **données comprises** | `docker compose --profile monitoring down -v`, puis supprimer le dossier |

La machine doit rester allumée, Docker lancé, pour que l'édition sorte à 7 h.

## En cas de problème

| Message | Quoi faire |
|---|---|
| `Docker ne répond pas` | lancer Docker Desktop, attendre qu'il soit prêt |
| `port is already allocated` | libérer le port, ou le changer dans `.env` (`PORT_*`) |
| `une base ... existe déjà` | une installation existe sur cette machine : cloner dans un dossier d'un autre nom |
| `Airflow n'est pas sain` | `docker compose logs airflow` ; vérifier la mémoire donnée à Docker |
| `édition refusée` | lire `data/editions/controles/AAAA-MM-JJ.json` (champ `refus`) |

Pour les incidents courants : [runbook.md](runbook.md) et [exploitation.md](exploitation.md).
