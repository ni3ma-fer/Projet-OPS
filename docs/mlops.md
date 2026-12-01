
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

Relecture de 4 thèmes (titres lus un par un). **À compléter avec une deuxième journée.**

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

## 8. Des sujets aux grands thèmes (version 2, remplacée par la version 3, voir section 9)

**Le constat :** 84 thèmes, c'est trop pour une édition. Le professeur demande environ 12 à 15
thèmes, sous forme de liste.

**Ce qu'on garde, ce qu'on ajoute :** le regroupement BERTopic continue de trouver ~85
**sujets** (une histoire précise : « le procès Sarkozy », « la Coupe de France »). On ajoute un
niveau au-dessus : chaque sujet est rangé dans un **grand thème** d'une liste fixe de 13
(`config/grands_themes.yaml`) + « Divers ». La gazette du TD 7 aura donc : grand thème → ses
sujets → leurs articles.

### Comment un sujet trouve son grand thème

1. Chaque grand thème est décrit par 3 à 5 phrases d'exemple génériques
   (« Le procès devant le tribunal, la cour d'assises a condamné… »).
2. Le modèle d'embedding (le même que pour les articles) transforme ces phrases en vecteurs ;
   leur moyenne est le **prototype** du grand thème.
3. Le **centre** d'un sujet est la moyenne des vecteurs de ses articles.
4. Le sujet va dans le grand thème dont le prototype est le plus proche (similarité cosinus).
   Si aucun ne dépasse **0,30**, il va dans « Divers ».

### Pourquoi cette méthode (comparatif du 01/12, 81 sujets, 846 articles)

| Méthode | Résultat | Verdict |
|---|---|---|
| A. Fusion automatique des sujets proches (agglomératif, k = 14) | un fourre-tout de 166 articles (Noël + grève + Marion Wagon + retraités), 4 groupes de 4 à 6 articles, noms illisibles | écartée |
| B. `nr_topics=15` de BERTopic | même principe que A (fusion par similarité), mêmes défauts | écartée |
| C. Liste fixe, sujet → grand thème le plus proche | 14 grands thèmes lisibles, de 7 à 127 articles, mêmes noms chaque jour | **retenue** |
| C bis. Vote des articles au lieu du centre du sujet | 9 sujets sur 81 changent, pas mieux (le frère de Brigitte Macron part en Sport) | écartée |

La liste fixe a deux avantages pour une gazette : les **noms sont lisibles** (« Justice »,
« Sport ») au lieu de mots-clés, et ce sont **les mêmes chaque jour**, donc un lecteur s'y
retrouve. Elle a une limite : un sujet vraiment nouveau tombe dans « Divers ». C'est surveillé
(seuil `part_divers` et alerte de dérive).

### Seuils ajoutés (`config/evaluation.yaml`)

| Seuil | Valeur | 01/12 |
|---|---|---|
| nombre de grands thèmes | 8 à 16 | 14 |
| plus gros grand thème | ≤ 35 % des articles rangés | 16,2 % (Justice) |
| part de « Divers » | ≤ 20 % (surveillance : 10 %) | 2,9 % |

Ils ne s'appliquent qu'aux runs qui ont des grands thèmes : un retour arrière vers une
version 1.x reste évaluable.

### Passage par le circuit de promotion (01/12, après-midi)

| Version | Changement | CI (jeu du 30/11) | Pipeline |
|---|---|---|---|
| 2.0.0 | grands thèmes | `ACCEPTE`, 14 grands thèmes | promue ; **erreur vue à la lecture** : les législatives espagnoles en « Politique » |
| 2.1.0 | exemples d'élections étrangères dans « International » | `ACCEPTE`, International 108 / Politique 85 | **promue**, l'Espagne passe en International |

C'est le cycle attendu : on lit les thèmes, on repère ce qui est absurde, on corrige par une
nouvelle version, le circuit l'évalue et la promeut.

### Voir la liste du jour

```sql
SELECT grand_theme, nb_sujets, nb_articles, sujets FROM grands_themes_du_jour;
```

### Limites connues

* Un sujet mélangé hérite d'un seul grand thème (ex. `teddy / riner / judoka` rangé en
  International parce que le sujet mêle Teddy Riner et l'Ukraine) : l'erreur vient du sujet.
* Les phrases d'exemple influencent le rangement : elles doivent rester génériques, sinon la
  liste colle à une seule journée. Les modifier = une nouvelle version.
* Le seuil « Divers » (0,30) a été choisi sur une seule journée.

## 9. Les actualités du jour (version 3, deuxième retour du professeur)

**Le constat :** les grands thèmes de la version 2 sont des rubriques (« Justice », « Sport »).
C'est de la **classification**, et ce n'est pas ce qui est demandé. Le professeur veut que le
regroupement sorte chaque jour **10 à 20 actualités** : des groupes d'articles qui racontent la
**même histoire**. Exemple : « Pedro Sánchez perd les législatives en Espagne » est une
actualité, et le groupe réunit les articles de toutes les sources qui en parlent.

**Ce qui change :** une actualité est un événement couvert par plusieurs rédactions, pas une
famille de sujets. La version 3.0.0 (`algorithme: actualites`) remplace BERTopic et la liste
des grands thèmes par trois étapes :

1. **Regrouper par histoire.** Regroupement hiérarchique des vecteurs des articles (distance
   cosinus, lien moyen), coupé à **0,40**. Deux articles ne finissent dans le même groupe que
   s'ils sont très proches, donc s'ils racontent le même fait.
2. **Garder ce qui est repris.** Un groupe devient une actualité s'il réunit au moins
   **3 articles** de **3 sources différentes**. Une histoire qu'une seule rédaction raconte
   n'est pas « l'actualité du jour ».
3. **Classer et couper.** Les groupes sont classés par nombre de sources, puis d'articles, et
   on garde les **20 premiers**. Le titre de l'article le plus proche du centre du groupe sert
   de nom : il se lit comme un titre de une. Les mots-clés (c-TF-IDF) viennent en plus.

Les autres articles (sujets isolés, peu repris) restent hors de la liste : environ 75 % des
articles d'une journée. C'est voulu. Ils sont dans la base mais ne font pas l'actualité du jour.

### Réglage (fenêtres de 24 h du 29/11, du 30/11 et du 01/12)

| Seuil de distance | Groupes repris par ≥ 3 sources | Cohésion la plus faible du top 20 | Constat |
|---|---|---|---|
| 0,35 | 46 (01/12) | 0,86 | groupes très serrés, des articles d'une même histoire restent dehors (la grève : 13 articles contre 17 à 0,40) |
| **0,40** | **15 à 53** | **0,82 à 0,84** | **retenu** : une histoire par groupe, au moins 15 actualités même le 29/11 (287 articles) |
| 0,45 | 18 à 59 | 0,79 à 0,82 | les dîners et accords de la présidentielle commencent à fusionner |
| 0,55 | 81 (01/12) | 0,72 | « Présidentielle 2027 » avale 68 articles sur plusieurs événements |

Exiger 2 sources au lieu de 3 ne change pas le top 20 du 30/11 ni du 01/12 (la 20e
actualité y a 4 ou 5 sources). Le 29/11, jour creux, cela ajoute 2 groupes couverts par
seulement deux rédactions.

### Seuils (`config/evaluation.yaml`, section `seuils_actualites`)

| Seuil | Valeur | Run du 01/12 (945 articles) |
|---|---|---|
| nombre d'actualités | 10 à 20 | 20 |
| plus grosse actualité | ≤ 10 % des articles (surveillance : 8 %) | 3,4 % (Sarkozy, 32 articles) |
| cohésion de chaque actualité | ≥ 0,75 (surveillance : 0,80) | 0,83 au plus bas |
| silhouette | ≥ 0,05 | 0,52 |

La **cohésion** est la similarité moyenne des articles avec le centre de leur actualité. Si
elle baisse, des histoires différentes se mélangent. Il n'y a **pas de seuil de bruit** pour
la v3, puisque 75 % des articles restent hors des actualités par construction. La dérive
compare chaque run aux jours précédents **du même algorithme**, pour ne pas confronter
20 actualités à 85 sujets BERTopic.

Les versions 1.x et 2.x gardent leurs seuils (`seuils`, `surveillance`) et le code sait
toujours les exécuter : un retour arrière vers la 2.1.0 fonctionne. La preuve : pendant le
cycle de promotion, la 2.1.0 a tourné à côté de la 3.0.0.

### Passage par le circuit (01/12, 13 h 36 UTC)

| Étape | Résultat |
|---|---|
| CI locale sur le jeu du 30/11 (850 articles, régénéré avec la source de chaque article) | `ACCEPTE`, 20 actualités, cohésion ≥ 0,82 |
| Le pipeline enregistre 3.0.0 comme candidate | `registre_evenements` : enregistrement |
| Deux runs sur la même fenêtre | 2.1.0 : 86 sujets, `accepte` ; 3.0.0 : 20 actualités, `accepte` |
| Promotion | 3.0.0 en production, 2.1.0 retirée ; 20 actualités publiées |

### La liste des actualités du 01/12 (run `cluster_20261201T133603Z_v3.0.0`)

| Rang | Actualité (titre de l'article central) | Sources | Articles | Mots-clés |
|---:|---|---:|---:|---|
| 1 | Nicolas Sarkozy condamné : dans le dossier libyen, la cour d'appel reste ferme | 14 | 32 | sarkozy, nicolas, libyen, affaire |
| 2 | Léon Marchand pulvérise son record du monde sur 200 m 4 nages et s'offre un premier titre mondial en petit bassin | 12 | 17 | bassin, marchand, léon, petit |
| 3 | Législatives en Espagne : majorité à droite, extrême droite en position de force, gueule de bois à gauche | 11 | 22 | droite, espagne, législatives, extrême |
| 4 | Présidentielle 2027 : les Écologistes et LFI parviennent à un accord de gouvernement derrière Jean-Luc Mélenchon | 11 | 17 | accord, écologistes, tondelier, mélenchon |
| 5 | Refus de mariage à Béziers : Robert Ménard condamné à une amende et un an d'inéligibilité | 11 | 12 | ménard, béziers, robert, inéligibilité |
| 6 | Présidentielle 2027 : que retenir du dîner organisé par Gérard Larcher avec Attal, Philippe, Lisnard et Retailleau ? | 11 | 11 | larcher, gérard, primaire, dîner |
| 7 | Présidentielle 2027 : un maire retire son parrainage à Teddy Riner à cause de ses positions sur l'Ukraine | 10 | 13 | teddy, riner, ukraine, judoka |
| 8 | Grève du 1er décembre pour la hausse des salaires | 9 | 17 | grève, salaires, mobilisation, journée |
| 9 | Guerre en Ukraine : Kiev bombardée en plein jour, plusieurs morts et des dizaines de blessés | 9 | 12 | kiev, ukraine, attaque, guerre |
| 10 | Savoie : un restaurant d'altitude qui refusait l'eau du robinet gratuite écope de 10 000 euros d'amende | 9 | 9 | restaurant, eau, amende, clients |
| 11 | Disparition de Marion Wagon : le profil de l'agriculteur visé par les nouvelles fouilles | 8 | 10 | wagon, marion, fouilles, disparition |
| 12 | Journée mondiale contre le sida | 8 | 10 | vih, sida, lutte, mondiale |
| 13 | Deux nouveaux pandas chinois arriveront au zoo de Beauval en janvier 2027 | 8 | 8 | pandas, beauval, nouveaux, arriveront |
| 14 | Primaire de la droite et du centre | 7 | 9 | candidat, présidentielle, élection, droite |
| 15 | Deux églises attaquées par des colons israéliens en Cisjordanie | 7 | 7 | israéliens, colons, églises, cisjordanie |
| 16 | Procès d'Émilie König : l'ancienne djihadiste condamnée à 16 ans de réclusion criminelle | 7 | 7 | könig, réclusion, émilie, condamnée |
| 17 | Salaires : le patronat veut protéger ses exonérations de cotisations | 6 | 6 | patrons, cotisations, salaires, coût |
| 18 | Présidentielle 2027 : Raphaël Glucksmann propose des « couscous de la République » face aux banquets du Canon français | 6 | 6 | glucksmann, canon, couscous, banquets |
| 19 | Guerre en Ukraine : l'Estonie ferme sa frontière avec la Russie | 5 | 8 | estonie, frontière, russie, sabotage |
| 20 | Bernard Pallot, qui avait tué sa femme gravement malade à sa demande, acquitté une nouvelle fois en appel | 5 | 5 | malade, pallot, octogénaire, acquitté |

Les titres sont raccourcis ici ; le titre complet est dans `actualites_du_jour.actualite`.

### Voir la liste du jour

```sql
SELECT grand_theme, nb_sujets, nb_articles, sujets FROM grands_themes_du_jour;
```

### Limites connues

* Un sujet mélangé hérite d'un seul grand thème (ex. `teddy / riner / judoka` rangé en
  International parce que le sujet mêle Teddy Riner et l'Ukraine) : l'erreur vient du sujet.
* Les phrases d'exemple influencent le rangement : elles doivent rester génériques, sinon la
  liste colle à une seule journée. Les modifier = une nouvelle version.
* Le seuil « Divers » (0,30) a été choisi sur une seule journée.

## 9. Les actualités du jour (version 3, deuxième retour du professeur)

**Le constat :** les grands thèmes de la version 2 sont des rubriques (« Justice », « Sport »).
C'est de la **classification**, et ce n'est pas ce qui est demandé. Le professeur veut que le
regroupement sorte chaque jour **10 à 20 actualités** : des groupes d'articles qui racontent la
**même histoire**. Exemple : « Pedro Sánchez perd les législatives en Espagne » est une
actualité, et le groupe réunit les articles de toutes les sources qui en parlent.

**Ce qui change :** une actualité est un événement couvert par plusieurs rédactions, pas une
famille de sujets. La version 3.0.0 (`algorithme: actualites`) remplace BERTopic et la liste
des grands thèmes par trois étapes :

1. **Regrouper par histoire.** Regroupement hiérarchique des vecteurs des articles (distance
   cosinus, lien moyen), coupé à **0,40**. Deux articles ne finissent dans le même groupe que
   s'ils sont très proches, donc s'ils racontent le même fait.
2. **Garder ce qui est repris.** Un groupe devient une actualité s'il réunit au moins
   **3 articles** de **3 sources différentes**. Une histoire qu'une seule rédaction raconte
   n'est pas « l'actualité du jour ».
3. **Classer et couper.** Les groupes sont classés par nombre de sources, puis d'articles, et
   on garde les **20 premiers**. Le titre de l'article le plus proche du centre du groupe sert
   de nom : il se lit comme un titre de une. Les mots-clés (c-TF-IDF) viennent en plus.

Les autres articles (sujets isolés, peu repris) restent hors de la liste : environ 75 % des
articles d'une journée. C'est voulu. Ils sont dans la base mais ne font pas l'actualité du jour.

### Réglage (fenêtres de 24 h du 29/11, du 30/11 et du 01/12)

| Seuil de distance | Groupes repris par ≥ 3 sources | Cohésion la plus faible du top 20 | Constat |
|---|---|---|---|
| 0,35 | 46 (01/12) | 0,86 | groupes très serrés, des articles d'une même histoire restent dehors (la grève : 13 articles contre 17 à 0,40) |
| **0,40** | **15 à 53** | **0,82 à 0,84** | **retenu** : une histoire par groupe, au moins 15 actualités même le 29/11 (287 articles) |
| 0,45 | 18 à 59 | 0,79 à 0,82 | les dîners et accords de la présidentielle commencent à fusionner |
| 0,55 | 81 (01/12) | 0,72 | « Présidentielle 2027 » avale 68 articles sur plusieurs événements |

Exiger 2 sources au lieu de 3 ne change pas le top 20 du 30/11 ni du 01/12 (la 20e
actualité y a 4 ou 5 sources). Le 29/11, jour creux, cela ajoute 2 groupes couverts par
seulement deux rédactions.

### Seuils (`config/evaluation.yaml`, section `seuils_actualites`)

| Seuil | Valeur | Run du 01/12 (945 articles) |
|---|---|---|
| nombre d'actualités | 10 à 20 | 20 |
| plus grosse actualité | ≤ 10 % des articles (surveillance : 8 %) | 3,4 % (Sarkozy, 32 articles) |
| cohésion de chaque actualité | ≥ 0,75 (surveillance : 0,80) | 0,83 au plus bas |
| silhouette | ≥ 0,05 | 0,52 |

La **cohésion** est la similarité moyenne des articles avec le centre de leur actualité. Si
elle baisse, des histoires différentes se mélangent. Il n'y a **pas de seuil de bruit** pour
la v3, puisque 75 % des articles restent hors des actualités par construction. La dérive
compare chaque run aux jours précédents **du même algorithme**, pour ne pas confronter
20 actualités à 85 sujets BERTopic.

Les versions 1.x et 2.x gardent leurs seuils (`seuils`, `surveillance`) et le code sait
toujours les exécuter : un retour arrière vers la 2.1.0 fonctionne. La preuve : pendant le
cycle de promotion, la 2.1.0 a tourné à côté de la 3.0.0.

### Passage par le circuit (01/12, 13 h 36 UTC)

| Étape | Résultat |
|---|---|
| CI locale sur le jeu du 30/11 (850 articles, régénéré avec la source de chaque article) | `ACCEPTE`, 20 actualités, cohésion ≥ 0,82 |
| Le pipeline enregistre 3.0.0 comme candidate | `registre_evenements` : enregistrement |
| Deux runs sur la même fenêtre | 2.1.0 : 86 sujets, `accepte` ; 3.0.0 : 20 actualités, `accepte` |
| Promotion | 3.0.0 en production, 2.1.0 retirée ; 20 actualités publiées |

Les 20 actualités du 01/12 : Sarkozy condamné en appel (14 sources), le record de Léon
Marchand, **les législatives en Espagne** (11 sources, 22 articles), l'accord Écologistes–LFI,
Robert Ménard condamné, le dîner de Gérard Larcher, Teddy Riner, la grève du 1er décembre,
Kiev bombardée, l'amende du restaurant savoyard, Marion Wagon, la journée contre le sida, les
pandas de Beauval, la primaire de la droite, les églises attaquées en Cisjordanie, le procès
d'Émilie König, le coût du travail, les banquets de Glucksmann, l'Estonie face à la Russie,
l'acquittement de Bernard Pallot.

### Voir la liste du jour

```sql
SELECT rang, nb_sources, nb_articles, actualite, mots_cles, sources
FROM actualites_du_jour;
```

### Limites connues

* Une grosse histoire peut se couper en deux actualités, par exemple deux angles de la
  présidentielle 2027 (accord Écologistes–LFI d'un côté, dîner de Larcher de l'autre). Ce sont
  bien deux faits différents, mais un lecteur peut les voir comme un seul sujet.
* Le classement favorise les histoires nationales, reprises partout. Un fait régional important
  mais couvert par une seule source n'y entre pas.
* La fenêtre glisse sur 24 h et le run passe toutes les 30 min : la liste évolue au fil de la
  journée. La gazette du TD 7 prendra le run publié à l'heure de l'édition.
* Le seuil 0,40 a été choisi sur trois journées. Il faudra le revoir avec plus d'historique.

## 10. Version 3.1.0 : POC, confiance, suivi et affichage

Le détail, avec tous les chiffres et les intervalles de confiance, est dans
[`docs/poc-actualites.md`](poc-actualites.md). En résumé :

* **Mesurer au lieu de choisir à l'œil.** 180 paires d'articles annotées « même histoire » ou
  non (`evaluation/paires-annotees.csv`). Chaque méthode est notée en précision, rappel et F1,
  avec un intervalle de confiance à 95 % calculé par bootstrap.
* **Modèle E5 et seuil 0,13.** F1 de 0,94 [0,89–0,98], contre 0,89 [0,84–0,94] pour la 3.0.0.
  E5 fait mieux dans 96 % des tirages, mais avec 180 paires l'écart reste à la limite du
  significatif.
* **Écartés après mesure :** le mélange avec les noms propres et la fusion des groupes
  proches. Le code reste, testé, et activable par la config (`poids_entites`, `fusion`).
* **Score de confiance par actualité :** une probabilité « même histoire » ajustée sur les
  paires annotées (régression logistique), moyennée sur les paires d'articles de
  l'actualité. Niveaux haute (≥ 0,90), moyenne (≥ 0,75) et faible. Sur les paires annotées,
  les actualités de confiance haute sont justes à 31 sur 31.
* **Titre de une :** pas de titre « EN DIRECT », pas de préfixe « Savoie. » ni « VIDÉO. ».
* **Suivi d'un run à l'autre** (migration 009) : une actualité qui continue garde son
  `suivi_id` et sa date de première apparition. On la reconnaît par les articles partagés
  dans la journée, ou par les mots-clés d'un jour à l'autre. La gazette affiche « nouvelle »,
  « depuis 5 h » ou « 2e jour », et l'évolution du nombre d'articles.
* **Affichage :**

  ```powershell
  docker exec gazette-airflow python -m gazette.actualites --articles 3
  docker exec gazette-airflow python -m gazette.actualites --html /opt/airflow/data/une-du-jour.html
  ```

  La première commande affiche la liste lisible dans le terminal. La seconde écrit la page
  « La une du jour » (`data/une-du-jour.html`), qu'on ouvre dans un navigateur : une carte par
  actualité, avec ses sources, sa confiance, son suivi et ses articles cliquables.

Promotion le 01/12 à 14 h 16 UTC : la CI (jeu du 30/11 régénéré avec E5) rend `ACCEPTE`. La
3.0.0 et la 3.1.0 tournent sur la même fenêtre de 946 articles, toutes les deux `accepte`. La
3.1.0 est promue avec 20 actualités et une confiance moyenne de 0,86.

**Version 3.2.0** (14 h 37 UTC) : on ne garde que les 15 actualités les plus reprises
(`nb_max: 15` au lieu de 20). La CI et le cycle réel (980 articles) l'acceptent, avec une
confiance moyenne de 0,84, et elle est promue. Le seuil bloquant reste « 10 à 20 actualités ».
