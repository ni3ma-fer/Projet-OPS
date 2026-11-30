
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
