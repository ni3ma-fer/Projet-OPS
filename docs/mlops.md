
# MLOps — Regroupement thématique (TD 5)

## 1. Choix techniques et architecture

* **Modèle d'embeddings :** `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions, multilingue français, exécution CPU rapide).
  * **Entrée :** `titre + extrait` de chaque article propre des dernières 24 heures.
  * **Cache persistant :** les vecteurs sont stockés dans PostgreSQL dans la table `embeddings` (`PRIMARY KEY (article_id, modele)`). Lors des exécutions suivantes du DAG, seuls les nouveaux articles sont vectorisés.
* **Algorithme de regroupement :** **BERTopic** (réduction dimensionnelle UMAP en distance cosinus + clustering HDBSCAN + extraction des mots-clés discriminants par c-TF-IDF).
  * **Justification :** HDBSCAN découvre automatiquement le nombre de thèmes du jour sans imposer un $k$ arbitraire et isole les articles isolés dans le bruit (`topic_num = -1`), ce qui évite de polluer les thèmes principaux.
* **Paramétrage :** tous les hyperparamètres (fenêtre temporelle, batch size, UMAP, HDBSCAN, n-grammes) sont externalisés dans `config/clustering.yaml`.

## 2. Traçabilité des runs et stockage en base

Le regroupement est exécuté automatiquement toutes les 30 minutes par la tâche `regrouper_themes` du DAG Airflow `collecte_sources` (après validation des contrôles qualité `controler`).

Chaque exécution est tracée dans PostgreSQL (migration `004_clustering.sql`) :

* **`runs_clustering` :** identifiant unique (`run_id`), fenêtre temporelle (`fenetre_debut`, `fenetre_fin`), volume et empreinte SHA-256 du jeu d'entrée (`nb_articles`, `hash_entree`), modèle d'embedding et version, paramètres complets en JSONB, métriques (`nb_themes`, `taille_mediane`, `part_bruit`, `silhouette`) et artefacts.
* **`themes` :** thèmes nommés (`nom`, `mots_cles`, `taille`) rattachés à un `run_id`.
* **`articles_themes` :** table de liaison entre les articles propres et leur thème pour un `run_id` donné.

### Version d'embedding

Chaque vecteur de la table `embeddings` est enregistré avec la version de la bibliothèque qui l'a calculé (colonne `version`, migration `005_embeddings_version.sql`, par exemple `sentence-transformers==6.3.0`). Le champ `version_embed` d'un run liste les versions de **tous** les vecteurs utilisés, cache compris, séparées par ` + `. Un run lancé à 100 % depuis le cache garde donc la vraie version. Les vecteurs calculés avant la migration n'ont pas de version enregistrée et sont lus comme `inconnue` ; ils disparaissent de la fenêtre de 24 h au fil des jours.

Exemple observé (30/11/2026) : `inconnue + sentence-transformers==6.3.0`.

### Requête pour inspecter les derniers runs

```sql
SELECT run_id, execute_le, nb_articles, nb_themes, taille_mediane, part_bruit, silhouette
FROM runs_clustering
ORDER BY execute_le DESC
LIMIT 5;
```

## 3. Thèmes du jour et run qui les a produits (30/11/2026)

**Run de référence : `cluster_20261130T180839Z`** (fenêtre de 24 h, config `config/clustering.yaml`, modèle `paraphrase-multilingual-MiniLM-L12-v2`).

| Métrique | Valeur |
|---|---|
| Articles en entrée | 1075 |
| Thèmes | 89 |
| Part de bruit | 13,67 % |
| Silhouette (cosinus, hors bruit) | 0,1871 |

Les plus gros thèmes de ce run (nom, nombre d'articles) :

| Thème | Taille |
|---|---|
| droite / espagne / extrême droite | 73 |
| sarkozy / nicolas sarkozy / nicolas | 58 |
| noël / marché / marché noël | 35 |
| championnat nations / nations / championnat | 24 |
| fouilles / marion / wagon | 19 |
| ukraine / guerre / guerre ukraine | 18 |
| mcdonald / portes / côte | 17 |
| homme / gign / balles | 17 |
| dupont / sud / antoine | 17 |
| lisnard / david lisnard / david | 17 |

Le dernier run (celui dont les thèmes sont en base) se retrouve avec :

```sql
SELECT run_id, execute_le, nb_articles, hash_entree, nb_themes, part_bruit, silhouette
FROM runs_clustering ORDER BY execute_le DESC LIMIT 1;
```

Les titres d'un thème : jointure `articles_themes` → `themes` → `articles_propres` sur `run_id`.

## 4. Relecture manuelle (journée du 30/11/2026)

Relecture de 4 thèmes (titres lus un par un). Une deuxième journée est relue en section 4 bis.

**Ce qui est bon**
* `fouilles / marion / wagon` : 8 titres sur 8 sur la même affaire (cold case, fouilles dans le Lot-et-Garonne), 7 sources différentes.
* `droite / espagne / extrême droite` (73 articles) : 23 titres sur 24 concernent les législatives espagnoles, couvertes par la PQN et la PQR. Un seul titre semble hors sujet (L'Humanité, à vérifier).
* `dupont / sud / antoine` : 7 titres sur 8 concernent la polémique Antoine Dupont après France–Afrique du Sud.

**Ce qui est absurde ou décevant, avec une hypothèse**
* `mcdonald / portes / côte` : fourre-tout de faits divers locaux (restaurant Flunch insalubre, bordel fermé à Gérone, braquage de McDonald's, urgences vétérinaires à Monaco, boulangerie qui ferme). *Hypothèse (non testée) :* l'embedding rapproche les articles par registre « actualité locale / commerces », et le nom vient de coïncidences de mots (`côte` = Côte-d'Or, `portes` = « ferme ses portes »). HDBSCAN avec `min_cluster_size: 4` accepte ce groupe hétérogène.
* Un même événement coupé en deux thèmes : France–Afrique du Sud est réparti entre `championnat nations` (24 articles) et `dupont / sud / antoine` (17). *Hypothèse :* le compte rendu du match et la polémique Dupont sont assez distincts dans l'espace des embeddings pour former deux clusters.
* Noms redondants (`sarkozy / nicolas sarkozy / nicolas`). *Hypothèse :* `ngram_range: [1, 2]` retient le mot en unigramme et en bigramme.
* Noms incomplets : « législatives » absent du thème espagnol. *Hypothèse :* c-TF-IDF retient les mots les plus distinctifs par rapport aux autres thèmes, pas les plus fréquents.
* Intrus isolés dans des thèmes cohérents (un article sur des joueuses de football en Bretagne dans le thème Dupont). *Hypothèse :* proximité thématique générale (« sport »).

## 4 bis. Relecture manuelle (journée du 01/12/2026)

Relecture de la liste des sujets du run publié le 01/12 (109 sujets rangés dans 14 grands thèmes, Divers compris) et d'un échantillon de 10 articles tirés au hasard (commandes `echantillon` et `relecture`, table `relectures`).

**Ce qui est bon**
* `grève / salaires / mobilisation` (29 articles, similarité 0,81) dans Social et travail, `lisnard / présidentielle / david` (52, 0,74) dans Politique, `bleus / afrique / équipe` (0,73) dans Sport.
* `espagne / droite / législatives` (48 articles) : le matin, le même sujet était coupé en deux (`droite / extrême / espagne` et `espagne / droite / extrême`) ; il est réuni sur ce run.
* Échantillon de 10 articles : **8 bien placés sur 10**, au-dessus du seuil de 70 % de `config/evaluation.yaml`.

**Ce qui est absurde ou décevant, avec une hypothèse**
* `teddy / riner / judoka` (20 articles) rangé en International. Les titres parlent de la campagne présidentielle de Teddy Riner, avec un angle Ukraine, et deux articles de rugby s'y sont glissés. *Hypothèse (non testée) :* l'angle Ukraine rapproche le centre du sujet du prototype International ; un sujet à cheval sur deux grands thèmes est rangé dans le plus proche.
* `pâté / croûte / breton` (14 articles, 0,61) rangé en Sport. *Hypothèse :* un mot de type « championnat » dans les titres rapproche le sujet du prototype Sport.
* L'affaire Sarkozy répartie entre Justice (trois sujets) et Politique (un sujet). *Hypothèse :* les sujets sont rangés un par un, rien ne regroupe ceux qui parlent du même événement.
* Sujets à faible similarité, donc fragiles : `chiens / éleveurs / loups` en Culture et loisirs (0,39), `séisme / magnitude / mexique` en Faits divers (0,39), `clinique / medical / genou` en Sciences et numérique. *Hypothèse :* leur centre est loin de tous les prototypes et le moins mauvais l'emporte.
* Dans l'échantillon de 10 articles, deux articles mal placés : un McDonald's qui ouvre dans un sujet sur les fermetures, et SOS Amitié dans un sujet sur les lycéens (sujets fourre-tout).

## 5. Corrections apportées après le premier run

Premier run : `cluster_20261130T175100Z` (1045 articles, 99 thèmes, bruit 17,22 %, silhouette 0,1605).

* **Accents et apostrophes supprimés dans les noms de thèmes** (`mdecin`, `dmolition`, `dantismitisme`). Cause : BERTopic nettoie le texte avec `re.sub(r"[^A-Za-z0-9 ]+", "", doc)` quand `language == "english"`, valeur par défaut. Correction : `language="french"` dans `BERTopic(...)` (les embeddings sont fournis, ce paramètre ne sert qu'à éviter ce nettoyage).
* **Mots vides dans les noms** (`de`, `du`, `ans de`). Correction : liste de mots vides français dans `config/stopwords_fr.txt`, référencée par `vectorizer.stop_words_fichier` dans `config/clustering.yaml` et enregistrée avec les paramètres du run.

**Attention aux comparaisons :** les runs n'ont pas le même jeu d'articles (`hash_entree` différent, 1045 puis 1075 articles). L'écart de `nb_themes` (99 → 89) ou de silhouette (0,16 → 0,19) ne s'attribue donc pas à ces corrections, qui ne touchent que le nommage, pas UMAP ni HDBSCAN. Pour comparer deux jeux de paramètres, il faut le même `hash_entree`.

## 6. Comparatif des trois approches et choix retenu (reprise)

Les trois approches sont lancées sur **exactement les mêmes articles et les mêmes vecteurs** (1071 articles des dernières 24 h, `hash_entree` = `65ec9e18c3a9b26a`) avec `scripts/comparer_clustering.py`. Le rapport complet est dans `docs/comparatif-clustering.md`.

| Approche | Paramètres | Thèmes | Taille médiane | Bruit | Silhouette | Durée |
|---|---|---|---|---|---|---|
| A. KMeans | k=23 (imposé) | 23 | 45 | 0 % | 0,101 | 1,1 s |
| B. HDBSCAN seul | min_cluster_size=4 | 44 | 7 | 55,1 % | 0,411 | 0,6 s |
| C. BERTopic (retenue) | UMAP + HDBSCAN + c-TF-IDF | 93 | 7 | 12,9 % | 0,186 | 62,3 s |

**Pourquoi BERTopic**
* **A. KMeans** oblige à fixer `k` alors que le nombre d'histoires varie chaque jour. Avec k=23, il fusionne des sujets sans rapport : le plus gros groupe (123 articles, « championnat / afrique / finale ») est un fourre-tout sportif. Aucun article n'est écarté, donc le bruit est rangé dans de vrais groupes.
* **B. HDBSCAN seul** trouve le nombre de groupes tout seul, mais sur les vecteurs bruts (384 dimensions) il classe **55 % des articles en bruit**. Pour un résumé de presse, perdre plus de la moitié des articles n'est pas acceptable. Sa silhouette élevée (0,41) ne veut pas dire qu'il est meilleur : elle n'est calculée que sur les articles gardés.
* **C. BERTopic** garde le principe de HDBSCAN (pas de `k`, bruit accepté) mais la réduction UMAP avant le clustering ramène le bruit à 13 %, avec des thèmes plus fins et des noms lisibles (c-TF-IDF). Il alimente directement `themes`.

**Limites de ce comparatif**
* Une seule journée, un seul jeu de paramètres par approche.
* Les silhouettes ne sont pas comparables entre approches (bruit exclu ou non). Qu'est-ce qu'un « bon » regroupement reste à définir au TD 6.
* Les noms de A et B sont calculés par TF-IDF, ceux de C par c-TF-IDF : les noms ne se comparent pas strictement.
* La durée de C (62 s) inclut la compilation numba d'UMAP au premier appel : ce n'est pas un benchmark.
* Coût de C : dépendances plus lourdes (torch, UMAP, numba) et plus de complexité que KMeans.

## 7. Évaluer, versionner, déployer (TD 6)

### Le circuit d'une version

```
PR qui modifie config/clustering.yaml (et incrémente `version`)
   │  CI « Modèle » : évaluation sur le jeu de la veille + contrôle du numéro de version
   ▼  recalée → PR rouge, rien ne bouge
merge dans dev
   │  le fichier mergé arrive dans le conteneur (volume ./config)
   ▼
pipeline, tâche regrouper_themes : la nouvelle version entre au registre comme `candidat`,
   │  puis un run avec la version en service ET un run avec la candidate, sur les mêmes articles
   ▼
tâche evaluer_modele : seuils + dérive → verdict sur chaque run
   ├─ candidate `accepte` → promue `production`, l'ancienne passe `retiree`, ses thèmes sont publiés
   ├─ candidate `recale`  → `recalee`, la version en service continue, alerte mail
   ├─ trop peu d'articles  → reste `candidat` (base neuve, collecte arrêtée), rejugée au passage suivant
   └─ candidate `revue`   → reste `candidat`, un humain décide (`python -m gazette.registre promouvoir`)
```

Aucun geste manuel entre le merge et la mise en production. Le pipeline ne lit plus les
paramètres dans le fichier : il lit ceux de la version `production` du registre. Le fichier
ne décrit que la version **proposée**.

### Les fichiers et les tables

| Quoi | Où |
|---|---|
| Seuils bloquants, règle de dérive, relecture, jeu de la CI | `config/evaluation.yaml` |
| Évaluation (seuils, dérive, verdict), commandes CI / relecture | `src/gazette/evaluation.py` |
| Registre, promotion, retour arrière | `src/gazette/registre.py` |
| Enchaînement dans le pipeline | `src/gazette/cycle.py`, tâches `regrouper_themes` → `evaluer_modele` |
| Verdict de chaque run | `runs_clustering.verdict`, `runs_clustering.evaluation` (détail JSON) |
| Registre | `versions_modele`, vue `version_en_service`, journal `registre_evenements` |
| Relectures humaines | `relectures` |
| CI de promotion | `.github/workflows/modele.yml` |
| Jeu de la veille pour la CI | `evaluation/jeu-reference.npz` (identifiants + vecteurs, aucun texte) |
| Fiche modèle | `docs/fiche-modele.md` |

### Les questions qu'on doit pouvoir poser au registre

```sql
-- Quelle version tourne ce matin, et avec quels paramètres ?
SELECT version, promue_le, par_qui, parametres FROM version_en_service;

-- Quel run a produit les thèmes en base, avec quel verdict ?
SELECT r.run_id, r.version_modele, r.verdict, r.nb_themes, r.part_bruit, r.silhouette
FROM runs_clustering r WHERE r.run_id = (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1);

-- Qui a changé quoi, et pourquoi ?
SELECT le, version, action, de_statut, vers_statut, par_qui, motif
FROM registre_evenements ORDER BY le DESC;
```

En ligne de commande : `docker exec -w /opt/airflow gazette-airflow python -m gazette.registre etat`
(et `historique`).

### Seuils et dérive

Les seuils ont été choisis à partir des runs du 30/11 (89 à 99 thèmes, 13 à 17 % de bruit,
silhouette 0,16 à 0,19, plus gros thème 6,8 %), avec une marge pour ne pas recaler une journée
d'actualité normale. Le détail est dans `config/evaluation.yaml` et `docs/fiche-modele.md`.

**Ce qu'on mesure :** des faits structurels (nombre de thèmes, bruit, thème géant, séparation).
**Ce qu'on ne mesure pas automatiquement :** qu'un thème a du sens pour un lecteur. Seule la
relecture humaine le dit (10 articles par relecture, table `relectures`).

**Dérive :** chaque run reçoit des alertes de surveillance (bruit > 20 %, silhouette < 0,15,
plus gros thème > 10 %, nombre de thèmes à ±50 % de la médiane des 7 jours précédents). Si la
même alerte revient deux jours de suite (dernier run évalué de la veille), le verdict est
`revue` : les thèmes sont publiés, une alerte part, et l'équipe décide d'un nouveau réglage
par une PR.

### Le retour arrière

```bash
# revenir à la version précédente
docker exec -w /opt/airflow gazette-airflow python -m gazette.registre retour-arriere \
    --par "Prénom Nom" --motif "pourquoi"
# ou vers une version précise
docker exec -w /opt/airflow gazette-airflow python -m gazette.registre retour-arriere \
    --vers 1.0.0 --par "Prénom Nom" --motif "pourquoi"
```

Le run suivant du pipeline utilise la version remise en service. Le fichier
`config/clustering.yaml` n'est pas modifié : la version qu'il décrit est déjà connue du
registre (`retiree`), elle n'est donc pas ré-enregistrée. Pour la remettre en service, on
relance la même commande.

### Ce qui a été exécuté le 01/12/2026 (preuves dans `registre_evenements`)

| Heure (UTC) | Action | Résultat |
|---|---|---|
| 09:07 | premier run : `1.0.0` entre au registre comme candidate | — |
| 09:10 | run `cluster_20261201T090747Z_v1.0.0` : 82 thèmes, bruit 12,6 %, silhouette 0,151 | `accepte`, **1.0.0 promue** |
| 09:17 | PR simulée : `1.1.0` (`ngram_range: [1, 1]`, noms sans doublon) ; CI locale `ACCEPTE` sur le jeu du 30/11 (842 articles) | 1.1.0 candidate |
| 09:18 | runs 1.0.0 et 1.1.0 sur les mêmes articles : 85 thèmes chacun | `accepte`, **1.1.0 promue**, 1.0.0 retirée |
| 09:18 | `retour-arriere` par Naim Fertas | **1.0.0 en service** |
| 09:19 | run du pipeline : il utilise bien 1.0.0 (`ngram_range: [1, 2]`), 92 thèmes publiés | `accepte` |
| 09:20 | `retour-arriere` par Naim Fertas | **1.1.0 en service** |
| 09:21 | candidate volontairement mauvaise `1.2.0` (`min_cluster_size: 80`) : 2 thèmes, le plus gros avec 80 % des articles, silhouette 0,04 | **`recale`** (3 seuils), 0 thème publié, alerte mail envoyée, 1.1.0 continue |

Effet de 1.1.0 sur les noms : `marion / marion wagon / wagon` devient `marion / wagon / fouilles`.
Le partitionnement est identique (le changement ne touche que le nommage), ce que confirment
les deux runs du même instant : 85 thèmes, même bruit, même silhouette.

### Limites de ce circuit

* La CI évalue sur **une** journée : un réglage peut passer sur la veille et échouer sur le
  jour même. Le pipeline le réévalue donc avant de promouvoir.
* Le jeu de la CI se régénère à la main (`python -m gazette.evaluation exporter-jeu`, dans le
  conteneur Airflow, puis copie dans `evaluation/`). Au-delà de 7 jours, la CI le signale.
* Pendant le cycle où une candidate existe, deux runs tournent (environ 2 × 30 s).
* « Le merge promeut » suppose que le fichier mergé arrive dans le conteneur : en local, via le
  volume `./config` ; sur l'infra fournie, au prochain déploiement.
* **Ce qui reste manuel** : un changement de **paramètres** (`config/`) est repris sans reconstruire l'image (volume monté), donc le circuit PR, CI, merge, promotion n'a pas de geste manuel pour ce cas. Un changement de **code** (`src/`, copié dans l'image) demande `docker compose up --build -d`.

## 8. Des sujets aux thèmes du jour (versions 3.0.0 à 3.2.0, retour du professeur)

**Le constat :** 84 thèmes, c'est trop pour une édition. Le professeur demande environ 12 à 15
thèmes, sous forme de liste, **et du clustering : les thèmes changent chaque matin avec
l'actualité**.

**Ce qu'on avait fait (versions 2.0.0 et 2.1.0, abandonnées) :** chaque sujet trouvé par
BERTopic était rangé dans une liste fixe de 13 grands thèmes écrits à la main
(`config/grands_themes.yaml`, supprimé en 3.0.0) + « Divers ». C'est de la classification : les
thèmes étaient choisis à l'avance et ne changeaient jamais. Le retour oral du professeur (01/12)
l'a écarté. Les essais de fusion automatique des sujets (agglomératif k = 14, `nr_topics=15`)
avaient donné un groupe fourre-tout de 166 articles.

### Version 3.0.0 : les thèmes sont les 15 plus gros sujets

Le regroupement BERTopic trouve ~100 sujets (une histoire précise : « le procès Sarkozy », « la
Coupe de France »). Les **15 plus gros** deviennent les thèmes du jour (`affichage.nb_themes`
dans `config/clustering.yaml`) ; les autres restent des « autres sujets ». 15 est un plafond,
pas une liste : aucun nom de thème n'est écrit nulle part, ils sortent des articles du jour.

Run `cluster_20261201T134440Z_v3.0.0` : `accepte`, 109 sujets, 10,7 % de bruit, silhouette 0,184.
**Relecture de 10 articles : 5 bien placés sur 10 (50 %), sous le seuil de 70 %.** Les erreurs
viennent de sujets fourre-tout : plusieurs histoires sous un nom de mots-clés (`amour / prénom /
m6`, `projet / débroussaillement / habitants`, `statue / musée / volée`, `gaz / prix / prime`,
`retraites / droit / entreprises`). Ils sont gros, donc ils entrent dans le top 15.

### Version 3.1.0 : on écarte les sujets fourre-tout par leur cohésion

**Idée :** la cohésion d'un sujet est la similarité cosinus moyenne de ses articles avec son
centre. Une histoire précise a une cohésion haute ; un fourre-tout, basse. On l'a mesurée sur le
run 3.0.0 (`scripts/diag_cohesion.py`) :

| Sujets du top 15 | Cohésion |
|---|---|
| les 5 fourre-tout relus à la main | 0,588 à 0,653 |
| les 10 thèmes cohérents | 0,705 à 0,843 |

Le seuil `affichage.cohesion_min: 0.68` coupe au milieu de ce vide. Un sujet sous le seuil n'est
pas affiché (il reste en base, colonne `affiche = false`). Les 15 thèmes sont pris parmi les
sujets cohésifs, du plus gros au plus petit. Garde-fou ajouté : `nb_themes_affiches_min: 10` dans
`config/evaluation.yaml` (un run qui n'affiche pas assez de thèmes est recalé).

Run `cluster_20261201T140500Z_v3.1.0` : `accepte`, 102 sujets dont **90 cohésifs**, 15 affichés
(cohésion de 0,70 à 0,89 : `sarkozy / libyen / nicolas`, `marion / wagon / disparition`,
`ménard / béziers / inéligibilité`, `estonie / frontière / russie`…).
**Relecture de 10 articles : 7 bien placés sur 10 (70 %), contre 50 % en 3.0.0.**

| Version | Thèmes affichés | Relecture |
|---|---|---|
| 3.0.0 | 15 plus gros sujets | 5 / 10 |
| 3.1.0 | 15 plus gros sujets cohésifs (≥ 0,68) | 7 / 10 |

### Version 3.2.0 : un titre lisible par thème

**Le besoin :** les noms en mots-clés (`teddy / riner / judoka`) se lisent mal dans une édition.
**Ce qu'on fait :** pour chaque thème, on prend l'article le plus proche du centre du groupe (parmi
les 5 plus centraux, en sautant les « EN DIRECT ») et on retire les préfixes de lieu ou de
rubrique (« Savoie. », « VIDÉO »). C'est un titre d'article réel, **sans LLM** (fonctions
`choisir_titre` et `nettoyer_titre` de `src/gazette/clustering.py`, testées dans
`tests/test_titre_theme.py`). Le titre est enregistré dans `themes.titre` (migration
`010_titre_theme.sql`) ; `nom` garde les mots-clés. La vue `themes_du_jour` expose `titre` et
`nom_affiche` (le titre, ou les mots-clés pour un run d'avant 3.2.0).

**Le regroupement ne change pas** : mêmes paramètres, mêmes métriques, donc la relecture de la
3.1.0 (7/10) reste valable. Seule l'étiquette affichée change.

Run `cluster_20261201T184509Z_v3.2.0` : `accepte`, aucune alerte de dérive, 112 sujets publiés,
version 3.2.0 promue en production.

**Vérification des titres** (`scripts/verif_titres.py`, lecture seule, run
`cluster_20261201T192003Z_v3.2.0`) : pour chacun des 15 thèmes affichés, le titre est celui d'un
article réel du thème (journal, date et lien retrouvés) : **0 titre sans article correspondant
sur 15**. Lecture de deux autres titres par thème : 10 thèmes cohérents avec leur titre, 2 un peu
larges ou étroits (Ukraine, IA), 3 titres trop précis pour un groupe plus large (voir les
limites). Lecture rapide faite à la main, pas une relecture chiffrée.

### Voir l'édition du jour

```sql
SELECT rang, taille, nom_affiche AS titre, nom AS mots_cles, round(cohesion::numeric, 3) AS cohesion
FROM themes_du_jour WHERE affiche ORDER BY rang;
```

Les articles d'un thème : jointure `articles_themes` → `themes` → `articles_propres`
(voir section 3). La relecture (`python -m gazette.evaluation echantillon`) ne tire ses 10
articles que dans les thèmes affichés.

### Seuils

Ceux de la section 7 s'appliquent tels quels (`nb_themes`, `part_bruit`, `plus_gros_theme`,
`silhouette`), plus `nb_themes_affiches_min` pour les runs 3.x. Les seuils « grands thèmes » de
`config/evaluation.yaml` ne s'appliquent qu'aux runs qui en ont (versions 2.x) : un retour arrière
vers 2.1.x reste évaluable.

### Passage par le circuit de promotion (01/12)

Trace dans `registre_evenements` : la 3.0.0 est enregistrée candidate à 13:30 UTC puis promue
(la 2.1.1 passe en `retiree`), la 3.1.0 est promue à 14:00 UTC, la 3.2.0 (titre lisible) est
enregistrée candidate puis promue à 18:45 UTC après un run `accepte`. Le retour arrière avait déjà été
exécuté et tracé le matin (2.1.1 remise en production par `ervin`, section 7). L'évaluation a été
faite en local sur les vraies données du jour ; la CI GitHub (workflow `Modèle`) évaluera la
version sur le jeu de la veille à l'ouverture de la PR.

**Un incident utile :** le premier run 3.1.0 (14:00) a tourné avant la reconstruction de l'image
Docker. Il utilisait donc la configuration 3.1.0 avec l'ancien code, sans calcul de cohésion, et a
été promu. Le run de 14:05, avec le bon code, l'a remplacé. Leçon : `config/` est monté en volume
(visible tout de suite), `src/` est copié dans l'image : un changement de code demande
`docker compose up --build -d` avant de lancer un cycle.

### Limites connues

* **Les noms sont des mots-clés** (`sarkozy / libyen / nicolas`), pas des rubriques (« Justice »).
  Depuis la 3.2.0, chaque thème a aussi un titre d'article.
* **Un titre d'article peut sembler trop précis pour un thème large.** Le 01/12, trois titres sur
  15 représentent mal leur groupe : « Michael Caine est mort à 93 ans » (le groupe réunit des
  décès sans rapport), la bijouterie des Hautes-Pyrénées (le groupe est « cambriolages »), la
  Fiat 500 près de Lyon (le groupe est « accidents de la route »). Pour l'édition, afficher les
  mots-clés du thème et le titre « à la une » ensemble, plutôt que le titre seul.
* **Le filtre ne retire pas tous les fourre-tout** : `octogénaire / malade / femme` (cohésion
  0,721, un fourre-tout de faits divers) a passé le seuil, et `accord / tondelier / écologistes`
  (0,809) contenait un intrus à la relecture.
* **Le seuil de 0,68 est calibré sur un seul jour** et la relecture porte sur 10 articles : 70 %
  est juste au seuil. Il faut le revérifier avec `scripts/diag_cohesion.py` les jours suivants.
* **Des sujets larges disparaissent de l'édition** (prix et pouvoir d'achat, Noël) quand leur
  cohésion est basse : on gagne en précision, on perd en couverture.
* **Un même événement peut faire plusieurs sujets**, donc occuper plusieurs places dans les 15
  (la présidentielle 2027 : Tondelier, Larcher, Lisnard ; l'affaire Sarkozy).
* Les sujets au-delà du 15ᵉ ne sont pas dans l'édition : le plafond est un choix de lisibilité.
  On le change par une PR, comme tout paramètre.

## 9. Comparaison avec l'approche hiérarchique (branche `feat/td6`)

Une autre branche de l'équipe regroupe les articles par **regroupement hiérarchique** (cosinus,
liaison moyenne) avec le modèle E5. Pour choisir entre les deux approches, nous les avons
mesurées sur les mêmes articles, avec les mêmes métriques, dans les deux modèles
(`scripts/comparer_td6_e5.py` et `scripts/comparer_f1.py`).

### 9.1 Mesure interne : silhouette et articles non rangés (1231 articles, 24 h)

| Modèle | Regroupeur | Groupes | Médiane | Non rangés | Silhouette |
|---|---|---|---|---|---|
| MiniLM | BERTopic (pipeline) | 108 | 8 | 13,2 % | 0,199 |
| MiniLM | Hiérarchique, seuil 0,6 | 121 | 5 | 11,9 % | 0,218 |
| E5 | BERTopic | 109 | 7 | 14,5 % | 0,157 |
| E5 | Hiérarchique, seuil 0,16 | 118 | 5 | 16,7 % | 0,187 |

La silhouette ne se lit qu'avec la part d'articles non rangés : elle monte quand on écarte
plus d'articles (hiérarchique MiniLM : 0,33 à 33 % non rangés, 0,57 à 69 %). À couverture
comparable, les deux regroupeurs sont proches et E5 n'améliore pas la silhouette.

### 9.2 Mesure externe : F1 sur 170 paires annotées « même histoire » ou non

| Modèle | Regroupeur | F1 | Intervalle à 95 % |
|---|---|---|---|
| MiniLM | **BERTopic (pipeline en service)** | 0,82 | 0,74 – 0,88 |
| MiniLM | Hiérarchique, seuil 0,4 | 0,90 | 0,84 – 0,94 |
| MiniLM | Hiérarchique, seuil 0,6 | 0,80 | 0,73 – 0,86 |
| E5 | BERTopic | 0,90 | 0,84 – 0,95 |
| E5 | Hiérarchique, seuil 0,13 (branche `feat/td6`) | 0,94 | 0,89 – 0,97 |
| E5 | Hiérarchique, seuil 0,16 | 0,82 | 0,76 – 0,88 |

### 9.3 Lecture

* La branche `feat/td6` (hiérarchique + E5, seuil 0,13) regroupe plus juste que la nôtre
  (0,94 contre 0,82, intervalles disjoints).
* Son F1 dépend du seuil, et le meilleur réglage laisse environ la moitié des articles non
  rangés (51 à 56 % mesurés). Aux seuils où le hiérarchique range autant d'articles que
  BERTopic (MiniLM 0,6 ; E5 0,16), son F1 est de 0,80 à 0,82, comme BERTopic.
* C'est donc un compromis entre précision des groupes et part d'articles rangés, pas une
  supériorité d'une méthode.

### 9.4 Décision

Nous gardons **BERTopic avec MiniLM** : il range près de 90 % des articles, reste dans la ligne
du TD 5 (comparaison avec KMeans et HDBSCAN seul), donne des mots-clés par sujet et fonctionne
avec toute la chaîne d'évaluation déjà validée (seuils, registre, relecture, retour arrière).

### 9.5 Limites

* Les seuils hiérarchiques ont été choisis sur les mêmes paires que celles qui les mesurent
  (avantage pour lui) ; BERTopic n'a pas été retouché.
* Les paires mesurent « même événement » et ont été annotées par une seule personne ; elles
  ont été tirées selon la similarité MiniLM.
* Les parts d'articles non rangés viennent de fenêtres différentes de celle des paires.
* Une seule journée mesurée. La silhouette est calculée en cosinus sur les vecteurs complets,
  ce qui favorise légèrement le regroupement hiérarchique.
* Le filtre « au moins 3 sources » et les titres d'événements de l'autre branche ne sont pas
  évalués ici.
