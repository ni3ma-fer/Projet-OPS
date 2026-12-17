# Infrastructure cible (Azure) : choix des services et budget

> TD 7 : choix écrits **avant** de déployer. Le déploiement (code Terraform dans `infra/`, budget et alerte réels, inventaire des ressources) viendra à la fin.
> Sources des prix : pages tarifaires Microsoft, relevées le 07/12/2026 ; les montants sont en dollars, ils peuvent varier. Ce qui n'a pas pu être relevé est marqué **à relever**.

## Ce dont la gazette a besoin

| Besoin | Charge réelle (mesurée) |
|---|---|
| Faire tourner Airflow et le pipeline (collecte toutes les 30 min, regroupement d'environ 1 min, édition à 7 h) | une dizaine de conteneurs au maximum, activité courte et régulière |
| Une base PostgreSQL | quelques centaines de Mo (739 articles dans la fenêtre de 24 h) |
| Servir l'édition (page HTML statique, URL stable) | une page par jour, trafic négligeable |
| Supervision (Prometheus, Grafana) | déjà dans `docker-compose.yml`, profil `monitoring` |
| Registre d'images | déjà ghcr.io (CI du TD 2) |

Contrainte du projet : budget zéro. Le seul crédit prévu est **Azure for Students : 100 $ à utiliser dans les 12 mois, sans carte bancaire**. Si le crédit est épuisé, l'abonnement est désactivé, ce qui joue le rôle de plafond. Il est réservé aux étudiants de 18 ans ou plus, vérifiés par adresse mail de l'école, et l'offre est limitée dans le temps : à demander dès maintenant.

## Calcul et orchestration

| Option | Coût / mois | Effort d'exploitation | Compétences de l'équipe | Verdict |
|---|---|---|---|---|
| **A. Une machine virtuelle B2s (2 vCPU, 4 Go) + Docker Compose** | environ 34 $ (France Central) + disque et IP | moyen : mises à jour de l'OS, sauvegardes à notre charge | **Docker Compose déjà utilisé**, c'est la configuration actuelle | **Retenue** |
| B. Azure Container Apps (tâches planifiées) | quasi nul au départ : les 180 000 premières secondes de vCPU et 360 000 Go-secondes par mois sont gratuits | faible côté serveur, mais il faut réécrire l'orchestration | Airflow ne s'y installe pas simplement : on perdrait les DAG du TD 3 à 7 | écartée |
| C. Kubernetes (AKS) | élevé pour notre taille (plan de contrôle et nœuds) | fort | à apprendre | écartée |
| D. VM B2ats_v2 (2 vCPU, 1 Go), environ 8 $ | la moins chère | faible | – | écartée : 1 Go ne suffit pas pour Airflow et le modèle de regroupement |

Choix : **A**. Même technologie qu'en local, donc rien à réapprendre, et on peut reproduire un incident sur son poste. Option B écartée, pas pour le prix mais parce qu'elle obligerait à remplacer Airflow, qui est l'objet du module.

**Mesure faite le 10/12 (TD 8) :** Airflow monte à 3,4 Go pendant un regroupement, et environ 3,9 Go avec tous les conteneurs, sans compter le système. La machine de 4 Go ne suffit donc pas : il faut la taille **8 Go** (type B2ms), 0,0944 $ l'heure en France Central, soit environ **69 $ par mois**. Ce prix et ceux d'Azure Monitor ont été relevés le 10/12 sur des sites tiers : à confirmer au calculateur Azure avant de déployer. La ligne B2s du tableau et du budget est à lire avec cette correction : le crédit de 100 $ couvre environ **1 mois et demi** s'il reste allumé en permanence.

## Base de données

| Option | Coût / mois | Effort | Compétences | Verdict |
|---|---|---|---|---|
| **A. PostgreSQL dans un conteneur sur la même VM** | 0 de plus (disque inclus) | sauvegarde à faire nous-mêmes (`pg_dump` planifié) | configuration actuelle | **Retenue** |
| B. Azure Database for PostgreSQL, serveur flexible, B1ms | **à relever** sur le calculateur Azure (prix non lisible sur la page) | faible : sauvegardes et mises à jour gérées | – | écartée : coût en plus, sans besoin de haute disponibilité |

Choix : **A**, avec une sauvegarde quotidienne. Limite assumée : si la VM disparaît, on dépend de la dernière sauvegarde. Les articles sont re-collectables sur 24 h seulement, donc la perte acceptable est « la fenêtre du jour ».

## Publication de l'édition

| Option | Coût / mois | Effort | Verdict |
|---|---|---|---|
| **A. Stockage Azure, site web statique** | quelques centimes (une page par jour) : **à confirmer au calculateur** | faible, URL stable, aucune machine à maintenir | **Retenue** |
| B. nginx sur la même VM | 0 de plus | moyen : la VM devient un point d'exposition public | écartée |
| C. Azure Static Web Apps | offre gratuite | faible, mais déploiement par dépôt Git, moins adapté à une publication quotidienne par script | écartée |

Choix : **A** sur le plan technique, **mais pas en accès public** : les conditions de la plupart des éditeurs interdisent la rediffusion (voir `docs/exploitation.md`). Tant qu'il n'y a pas d'accord, l'édition reste à accès restreint. À valider avec l'enseignant avant de déployer.

## Supervision et registre

- **Supervision** : Prometheus, Alertmanager et Grafana sur la même VM (comparaison ci-dessous).
- **Registre** : on garde **ghcr.io**. Écarté : Azure Container Registry (coût fixe mensuel pour un besoin déjà couvert gratuitement).

### Nos outils ou ceux d'Azure (TD 8)

| Critère | Nos outils (retenus) | Azure Monitor et Log Analytics |
|---|---|---|
| Coût | 0 en plus de la VM | 5 Go de journaux gratuits par mois, puis environ 2,30 $ par Go (prix catalogue East US) ; alertes facturées en plus |
| État | en service et testés (alertes reçues, panne simulée) | à refaire |
| Local et cloud | la même configuration, versionnée dans le dépôt | cloud seulement |
| Si la VM tombe | **la supervision tombe avec elle** | continue de voir et d'alerter |

Choix : nos outils. Le coût n'est pas l'argument principal, notre volume de journaux tiendrait probablement dans l'offre gratuite. Limite assumée : une VM éteinte n'envoie aucune alerte. Au déploiement, ajouter une alerte Azure « la VM ne répond plus ».

Le tableau de bord affiche le coût consommé : `COUT_CLOUD_EUROS` dans `.env`, 0 tant que tout est local.

## Déploiement

Fait à la fin du module, par choix : le crédit ne couvre qu'environ un mois et demi. Date : **à fixer par l'équipe**.

## Région

**France Central** : données et lecteurs en France, prix de la VM B2s parmi les plus bas d'Europe (0,047 $ l'heure). À vérifier au déploiement : un abonnement étudiant peut n'autoriser que certaines régions ; si France Central est refusée, prendre West Europe (0,048 $ l'heure pour la même VM), ce qui ne change pas le budget de façon notable.

## Estimation du budget

| Poste | Estimation / mois |
|---|---|
| VM B2s, allumée en permanence (730 h × 0,0472 $) | 34,5 $ |
| Disque géré, adresse IP publique | quelques dollars : **à relever** |
| Stockage de l'édition | quelques centimes : **à confirmer** |
| PostgreSQL, Prometheus, Grafana, registre | 0 (sur la VM / ghcr.io) |
| **Total** | **environ 40 à 45 $ par mois** |

Avec 100 $ de crédit, cela représente **environ 2 mois** d'exploitation, pas 12. Le crédit ne couvre donc qu'une période de démonstration, ce qui est cohérent avec un projet de module. Trois leviers pour tenir plus longtemps, à décider au déploiement : éteindre la VM hors période d'évaluation (une VM arrêtée mais allouée coûte quand même, il faut la **désallouer**), prendre la taille de VM juste suffisante grâce à la mesure de mémoire, ou ne déployer qu'à la fin du module.

## Budget et alerte (à créer au déploiement, par code)

- Budget de **100 $** sur l'abonnement, avec alertes à **50 %, 80 % et 100 %**, envoyées par mail à l'équipe.
- Une alerte mensuelle plus serrée à **45 $**, pour détecter une dérive avant la fin du crédit.
- Chaque ressource porte une étiquette `projet=gazette` pour que l'inventaire des coûts soit lisible.
- Une ressource oubliée est le risque principal : l'inventaire final liste tout ce qui consomme, avec son coût réel, et sert à tout supprimer en fin de module.

## Inventaire des ressources (TD 9)

Ce qui tourne aujourd'hui : un poste de développement, aucune ressource Azure.

| Service | Rôle | Plafond mémoire | Port sur `127.0.0.1` | Données | Depuis |
|---|---|---|---|---|---|
| postgres | base métier et base Airflow | 1 Go | 5432 | volume `postgres_data` | TD 2 |
| airflow | collecte, regroupement, édition | 5 Go | 8080 | `data/`, volume `hf_cache` | TD 2 |
| metriques | exporteur de métriques | 256 Mo | 8000 | lit `data/` | TD 8 |
| node-exporter | métriques de la machine | 128 Mo | aucun | – | TD 8 |
| prometheus | collecte des métriques, règles d'alerte | 512 Mo | 9090 | volume `prometheus_data` (7 jours) | TD 2, règles TD 8 |
| alertmanager | envoi des alertes | 128 Mo | 9093 | volume `alertmanager_data` | TD 8 |
| grafana | tableau de bord | 768 Mo | 3000 | volume `grafana_data` | TD 2, tableau TD 8 |
| sauvegarde | `pg_dump` et éditions, chaque jour | 256 Mo | aucun | `data/sauvegardes` (7 jours) | TD 8 |
| droits, migrations, db-roles, pipeline, scan-secrets | tâches ponctuelles | 128 à 512 Mo | aucun | – | TD 2 à 9 |

Plafonds des huit services permanents : 8 Go au total. Pic réellement mesuré au TD 8 : environ 3,9 Go.

Hors du poste : le dépôt GitHub public, les images prévues sur ghcr.io (rien de publié tant que `main` n'a pas reçu le code), le compte d'envoi des alertes.

## Coût (TD 9)

| | Montant | Source |
|---|---|---|
| Coût réel Azure | **0 $** attendu : aucune ressource créée | **à confirmer dans Cost Management de l'abonnement** (date et montant à noter ici) |
| Estimation si la VM B2ms (8 Go) tourne en permanence | 730 h × 0,0944 $ = **68,9 $ par mois** | prix France Central relevé le 11/12 sur des sites tiers, à confirmer au calculateur Azure |
| Disque, adresse IP, stockage | en plus | **à relever** |

L'estimation de 40 à 45 $ plus haut portait sur la B2s de 4 Go, trop petite : elle n'est plus valable.

## Chiffrement (TD 9)

Vérification : `bash scripts/verif_chiffrement.sh`, lancée le 11/12/2026 à 18 h 11. Six ports publiés, tous sur `127.0.0.1`.

| Liaison ou donnée | Chiffré ? | Constat |
|---|---|---|
| Vers les sources RSS | oui, TLS | 23 sources lues en HTTPS avec certificat vérifié ; la 24e (Sud Ouest) répond 403 |
| Vers le serveur de mail (alertes) | oui, STARTTLS ou TLS | `smtp.gmail.com:587` en TLS 1.3 depuis le conteneur ; Alertmanager exige TLS par défaut |
| Entre les services et la base | **non** | `ssl = off` ; 8 connexions réseau en clair, 0 chiffrée ; réseau Docker interne à la machine |
| Vers l'édition | sans objet | fichier local, pas servi sur le réseau ; HTTPS obligatoire au déploiement |
| Interfaces Airflow, Grafana, Prometheus | **non** (HTTP) | accessibles seulement depuis le poste (`127.0.0.1`) |
| Base au repos | selon le disque | pas de chiffrement par PostgreSQL ; mots de passe hachés (`scram-sha-256`) |
| Sauvegardes au repos | **non** | fichier `pg_dump` lisible (`PGDMP`), sur le même disque que la base |

Risque accepté en local : pas de données personnelles, rien d'exposé sur le réseau. Avant un déploiement : disque chiffré par Azure à vérifier, sauvegardes copiées hors de la VM et chiffrées.

## Optimisation proposée et chiffrée (TD 9)

**Proposée : n'allumer la VM que 3 heures par jour (5 h à 8 h), au lieu de 24.**

| | En permanence | 3 h par jour |
|---|---|---|
| Heures facturées par mois | 730 | 90 |
| Calcul (0,0944 $ l'heure) | 68,9 $ | **8,5 $** |
| Mois couverts par 100 $ de crédit (calcul seul) | environ 1,5 | environ 11 |

Gain estimé : **environ 60 $ par mois**. Contreparties : la collecte ne tourne que dans la fenêtre (il faut mesurer combien d'articles de moins de 24 h les flux listent encore à 5 h), pas de supervision le reste du temps, démarrage et désallocation à écrire en code. **Pas appliquée ni testée.**

Autres pistes :

| Piste | Gain | Coût |
|---|---|---|
| Ne plus publier les ports 5432, 8000 et 9093 | 3 ports fermés sur 6 | plus d'accès direct à la base depuis le poste (`docker compose exec` reste possible) |
| Utiliser les images publiées par la CI au lieu de les construire | la construction prend 244 s sur les 464 s mesurées ; le gain net (moins le téléchargement) reste à mesurer | publier les images, donc merger dans `main` |

