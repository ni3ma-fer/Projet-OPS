# Runbook de La gazette

Une alerte arrive par mail (`[gazette] FIRING <nom>`). Va à sa section. Toutes les commandes se lancent à la racine du dépôt.

**D'abord, 1 minute pour situer la panne :**

```bash
docker compose --profile monitoring ps -a        # qui est arrêté ?
curl -s http://localhost:8000/metrics | grep "_up "   # base, Airflow, fichiers
```

Tableau de bord : http://localhost:3000, « La gazette ». Alertes en cours : http://localhost:9090/alerts.

Après la réparation : attendre le mail `RESOLVED`, puis noter l'incident dans `docs/journal.md` (heure de l'alerte, cause, geste, heure du retour).

## Qui prévenir

| Quand | Qui |
|---|---|
| À la réception de l'alerte | le responsable de la semaine (`docs/exploitation.md`) ; le mail d'alerte arrive à Ervin |
| Pas résolu en 30 minutes, ou édition menacée pour 7 h 30 | les autres membres de l'équipe (Arnaud, Naim) |
| Réclamation d'un éditeur, ou doute sur la conformité | arrêter la source concernée, puis prévenir l'enseignant |

## A. EditionNonPubliee — « il est 7 h 12 (ou 7 h 30) et l'édition n'est pas là »

La page de la veille reste en ligne : le lecteur voit une édition ancienne, pas une page cassée.

1. Le run de 7 h a-t-il tourné ? http://localhost:8080, DAG `edition_du_matin`.
2. Pourquoi l'édition a-t-elle été refusée ? Champ `refus` de `data/editions/controles/AAAA-MM-JJ.json`.

| Constat | Cause probable | Geste |
|---|---|---|
| aucun run aujourd'hui | machine ou Airflow arrêtés | `docker compose up -d`, puis relancer (étape 3) |
| `heure_limite` seul | run tardif | relancer avec `--hors-horaire` (étape 3) |
| `articles_suffisants`, `sources_suffisantes` | collecte en panne | section B, puis relancer |
| `fraicheur`, `themes_suffisants` | regroupement ancien ou raté | relancer avec `--forcer-regroupement` |
| tâche en erreur (pas un refus) | base ou modèle | logs de la tâche ; section D ou F |

3. Publier à la main (l'édition compte quand même comme manquée pour le SLO) :

```bash
docker compose exec airflow python -m gazette.matin --hors-horaire
```

Réparé quand : « Publiée ? » affiche OUI sur le tableau de bord.

Ne jamais contourner un autre contrôle que l'heure limite : une édition fausse est pire qu'une édition absente.

## B. CollecteArretee ou OrdonnanceurArrete — plus de collecte

**Ordonnanceur arrêté, ou runs bloqués en `queued`** (vu après une coupure de la base, le 10/12) : `docker compose restart airflow`. Le conteneur peut rester « Up » alors qu'Airflow ne travaille plus.

```bash
docker compose ps airflow
docker logs gazette-airflow --since 2h 2>&1 | grep -iE "error|collecte" | tail -n 30
```

- Airflow arrêté : `docker compose up -d airflow`.
- Airflow actif mais aucun run : vérifier que le DAG `collecte_sources` n'est pas en pause.
- Toutes les sources en échec : problème de réseau. Tester `docker compose exec airflow curl -sI https://www.lemonde.fr/rss/une.xml`.

Relancer : `docker compose exec airflow airflow dags trigger collecte_sources`.

Réparé quand : « Dernière collecte » repasse sous 30 minutes.

Juste après le rallumage de la machine, l'alerte peut sonner puis se résoudre seule au premier passage.

## C. RejetsSourceEleves — plus de 50 % de rejets sur une source

Les doublons exacts et approchés sont exclus du calcul : les titres d'un même groupe (Le Progrès, Le Dauphiné…) partagent des articles, ce qui dépasse 50 % un jour normal. Le calcul ne porte que sur les sources d'au moins 5 articles hors doublons.

```bash
docker compose exec postgres psql -U gazette -d gazette -c "SELECT regle, count(*) FROM rejets WHERE source = 'NOM DE LA SOURCE' AND rejete_le > now() - interval '24 hours' GROUP BY 1 ORDER BY 2 DESC;"
```

- `R06_titre_vide`, `R08_encodage`, `R07_date_future` : le flux a changé de format. Ouvrir l'URL du flux (`sources.csv`).
- `R01` à `R05` : la source publie surtout du hors-actualité ; revoir la règle ou la source.
- Si le flux est cassé durablement : désactiver la source dans `sources.csv` (PR), et le noter au journal.

## D. BaseInjoignable — la base ne répond pas

```bash
docker compose ps -a postgres
docker logs gazette-postgres --tail 30
docker compose up -d postgres
```

- **Base pleine** (`No space left on device` dans les logs) : `docker system df`, puis `docker image prune`. Ne jamais supprimer le volume `postgres_data`.
- **Données perdues ou corrompues** : restaurer la dernière sauvegarde (section G).

Réparé quand : `gazette_base_up 1`. Airflow utilise le même serveur PostgreSQL : vérifier `docker compose ps -a airflow` et le relancer s'il est arrêté (`docker compose up -d airflow`), puis relancer la collecte (section B).

## E. SupervisionAveugle — les métriques ne sont plus lues

Tant que cette alerte sonne, les autres sont muettes.

```bash
docker compose --profile monitoring ps -a metriques
docker logs gazette-metriques --tail 30
docker compose --profile monitoring up -d metriques
```

## F. Le modèle plante ou son run est recalé (pas d'alerte dédiée)

- Un run recalé n'est pas publié : le dernier run accepté reste en service. Voir « Le modèle sur 30 jours ».
- Un run à 0 article juste après un redémarrage est normal.
- Tâche `regrouper_themes` en erreur : lire ses logs dans Airflow. Si la mémoire manque (`Killed`), fermer les autres programmes puis relancer.
- Si le modèle reste en panne à 7 h, aucune édition n'est publiée : section A.

## G. Sauvegarde et restauration

Une sauvegarde par jour dans `data/sauvegardes` (base métier et éditions, 7 jours gardés). Elle est sur le même disque que la base : elle protège d'une erreur ou d'une base corrompue, pas d'un disque mort.

```bash
docker compose --profile monitoring exec sauvegarde sh -c 'sh /scripts/sauvegarder.sh une-fois'   # maintenant
docker compose --profile restauration run --rm restauration                                       # tester, sans rien toucher
```

**Restaurer pour de vrai** (remplace le contenu de la base en service) :

```bash
docker compose stop airflow
docker compose --profile monitoring exec sauvegarde sh -c 'pg_restore -d "$PGDATABASE" --clean --if-exists --no-owner "$(ls -1 /data/sauvegardes/base-*.dump | tail -n 1)"'
docker compose --profile monitoring up -d      # redémarre Airflow et recrée le rôle de lecture
```

Pas dans la sauvegarde : la base d'Airflow (historique des runs), `data/raw` (48 h), `data/etat`, le fichier `.env` et les mots de passe.

## H. Une source renvoie des milliers d'articles

Au-delà de 500 items par flux et par passage, le reste est ignoré (ligne `flux_tronque` dans les logs d'Airflow). Les doublons sont ensuite rejetés au nettoyage. Si le flux est devenu aberrant, désactiver la source dans `sources.csv`.

## Exercice de panne

`bash scripts/exercice_panne.sh` coupe la base, chronomètre l'alerte, puis attend la réparation (section D).
