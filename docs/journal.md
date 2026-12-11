# Journal de bord

> TD 7 : une entrée par événement notable (mise en service, incident, changement). Les plus récentes en haut.
> Format : date, ce qui s'est passé, ce qu'on a fait, ce qu'on retient.

## 2026-12-07 — Mise en service de l'édition de 7 h

**Ce qui est en place.** Le DAG `edition_du_matin` (Airflow, tous les jours à 7 h heure de Paris) enchaîne : regroupement évalué, génération de l'édition, 8 contrôles en sortie, publication, métriques. Sans geste humain. Une édition refusée par un contrôle laisse sa trace dans `controles/AAAA-MM-JJ.json` et la page de la veille reste en ligne.

**Premier test en conditions réelles (lancement manuel, hors horaire).**

| Mesure | Valeur |
|---|---|
| Regroupement + évaluation, refaits | 59,6 s |
| Génération, contrôles, publication | 0,07 s, 0,01 s, 0,00 s |
| Articles dans la fenêtre de 24 h | 739 |
| Sources | 24 |
| Thèmes affichés, articles affichés | 15, 75 |
| Contrôles en sortie | 8 sur 8 OK (`heure_limite` ignorée : lancement manuel) |
| Prochaine exécution planifiée | 2026-12-08 à 07:00 (Paris) |

**Incident 1 : droits sur `data/`.** Le conteneur `pipeline` (uid 1000) ne pouvait pas écrire `data/metriques` (créé par Airflow, uid 50000), et Airflow n'aurait pas pu écrire `data/editions` (créé par `pipeline`). Le DAG de 7 h aurait échoué pour cette seule raison.
- Correction : `chmod -R a+rwX` sur `data/editions`, `data/metriques`, `data/rapports`, `data/etat`, lancé en root dans un conteneur.
- À retenir : après une recréation de `data/`, refaire cette commande (voir `docs/exploitation.md`).

**Incident 2 : Docker arrêté du 02 au 07/12.** Aucune collecte pendant cette période, relance le 07/12 à 11 h 43. La fenêtre de 24 h était donc remplie par la reprise du jour seulement. L'absence d'alerte pendant l'arrêt est la limite connue : la supervision (TD 8) doit détecter une collecte qui ne tourne plus.

**Défaut trouvé pendant le test et corrigé.** Le regroupement pouvait porter sur une fenêtre plus ancienne que le moment de la génération, et le contrôle de fraîcheur échouait à tort à 24,0 h. L'édition filtre maintenant les articles de plus de 24 h au moment de la génération.

**Limites connues de la qualité des thèmes.** Certains thèmes sont des fourre-tout (accidents, sports) et quelques articles sont à côté de leur thème. Les seuils des contrôles (`config/edition.yaml`) restent à valider par l'équipe.

**Première édition planifiée : 2026-12-08, 07:00.** Pas d'édition les 08 et 09/12 : la machine était éteinte à 7 h.

## 2026-12-10 — Supervision (TD 8)

**Première alerte réelle.** `EditionNonPubliee` en FIRING vers 13 h 08, mail reçu. Cause : pas d'édition publiée ce jour (essai de 12 h 10 refusé par `heure_limite`).

**Runs recalés.** Deux runs à 0 article à 11 h 55, juste après le redémarrage de la machine, refusés par l'évaluation. Les suivants sont acceptés.

**Test de restauration** (13 h 15), dernière sauvegarde rechargée dans un serveur PostgreSQL vide :

- sauvegarde : 7 s, 22 Mo ; restauration : 12 s ;
- 13 tables sur 13 avec le même nombre de lignes qu'en service (5 300 articles propres, 74 runs) ; 1 édition récupérée ;
- ce qui manque : base d'Airflow (historique des runs), `data/raw`, `data/etat`, `.env`, rôles et mots de passe (le rôle de lecture est recréé par `db-roles`) ;
- limite : la sauvegarde est sur le même disque que la base.

**Panne simulée : base coupée** (`scripts/exercice_panne.sh`).

| | Essai 1 | Essai 2, après correction |
|---|---|---|
| Coupure | 13:21:38 | 13:56:08 |
| Alerte `BaseInjoignable` | 13:23:38 (120 s) | 13:58:33 (145 s) |
| Base relancée à la main (runbook D) | 13:24:26 | après l'alerte |
| Alerte résolue | vers 13:25:30 | 14:00:36 (panne totale 268 s) |
| Collecte repartie | 13:27:34, après `docker compose restart airflow` | 14:00:53, sans geste |

- Découverte de l'essai 1 : base revenue, mais Airflow restait « Up » sans travailler (run bloqué en `queued`). Aucune alerte avant `CollecteArretee`, soit plus de 2 h : l'édition de 7 h pouvait être manquée.
- Corrections : contrôle de santé qui relance Airflow après 5 échecs de suite (1 redémarrage automatique à l'essai 2) ; alerte `OrdonnanceurArrete` ; runbook B.
- Aussi ajouté : plafond de 500 articles par flux, pour une source qui en renverrait des milliers (testé avec 10 000).

**État des engagements au 10/12 (à suivre jusqu'au TD 10).**

| Indicateur | Cible | Mesuré |
|---|---|---|
| Édition publiée avant 7 h 30 | 95 % des jours | 0 % sur 4 jours (machine éteinte la nuit) |
| Secrets dans l'historique git | 0 | 0 |
| Items bruts au-delà de 48 h | 0 | 0 |
| Extraits de plus de 300 caractères | 0 | 0 |

À retenir : le premier engagement ne peut pas être tenu sur un poste éteint la nuit. C'est l'argument principal pour le déploiement.

## 2026-12-11 : édition refusée, machine démarrée après 7 h

Édition générée à 12 h 20 puis refusée par le seul contrôle `heure_limite` (les 7 autres sont OK : 538 articles, 23 sources, 15 thèmes). La page publiée n'est pas modifiée. Même cause que les jours précédents : le poste est éteint à 7 h.

Journaux avec identifiant de passage vérifiés sur un run manuel de `collecte_sources`. L'évaluation signale une dérive de la silhouette : à revoir si elle se répète le 12/12.

## 2026-12-11 : TD 9, infrastructure en code

**Secrets.** Les mots de passe de `gazette` et `airflow` étaient publiés dans l'historique git. Rotation par `bin/secrets rotation` ; les anciens sont refusés (`scripts/verif_anciens_mdp.sh`).

**Reconstruction de zéro.** Premier essai en échec : sur une base vide, la version du modèle était recalée définitivement et plus aucune édition n'aurait été publiée. Corrigé ; second essai : 7 min 44 s jusqu'à l'édition publiée.

**Alertes reçues depuis la mise en service** (17 mails relevés le 11/12 à 18 h, heures de Paris ; à compléter avant le TD 9).

| Date | Alerte (mail) | Cause | Suite |
|---|---|---|---|
| 30/11, 12 h 04 | contrôle de qualité `test_alerte` | test déclenché à la main | aucune |
| 30/11, 12 h 06 | `aucun_titre_vide` et `taux_rejet_par_source` | seuil de rejet abaissé à 0,01 pour déclencher l'alerte (`docs/qualite.md`) ; un titre vide | essai réussi |
| 10/12, 11 h 55 | évaluation du regroupement recalée | run sur 0 article | thèmes en base inchangés ; même cause que l'échec de reconstruction du 11/12, corrigée |
| 10 et 11/12 | `EditionNonPubliee` : 6 mails, 4 résolutions | pas d'édition du jour après 7 h 30 (poste éteint à 7 h, exercices) | runbook section A |
| 10/12 | `BaseInjoignable` : 2 mails, 2 résolutions | panne simulée | runbook, reprise automatique |

Prometheus compte, sur 7 jours (`scripts/historique_alertes.py`), 9 épisodes d'`EditionNonPubliee` et de `BaseInjoignable`, dont 7 d'`EditionNonPubliee`. Chaque redémarrage de la pile coupe et rouvre l'épisode : ce ne sont pas 7 incidents distincts. Aucun mail depuis le 11/12 à 12 h 52 alors que l'alerte a repris l'après-midi : probablement le délai de rappel de 12 h d'Alertmanager (**à vérifier** dans ses journaux).

**Constats des vérifications du 11/12 à 18 h 11.**

- Dérive : un seul écart, `main` non protégée.
- Sud Ouest répond 403 : dernier succès le 07/12, 6 échecs consécutifs au relevé de 12 h 19. L'éditeur a aussi une réserve contre la fouille de textes (`sources.csv`). **Décision d'équipe à prendre** : désactiver la source ; aucun contournement.

