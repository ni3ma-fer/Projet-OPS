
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

### Requête pour inspecter les derniers runs

```sql
SELECT run_id, execute_le, nb_articles, nb_themes, taille_mediane, part_bruit, silhouette
FROM runs_clustering
ORDER BY execute_le DESC
LIMIT 5;
```
