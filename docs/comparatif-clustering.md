# Comparatif des approches de regroupement (2026-11-30)

1071 articles des dernières 24 h, `hash_entree` = `65ec9e18c3a9b26a`, mêmes vecteurs pour les trois approches.

| Approche | Paramètres | Thèmes | Taille médiane | Bruit | Silhouette | Durée |
|---|---|---|---|---|---|---|
| A. KMeans | k=23 (impose) | 23 | 45 | 0.0% | 0.101 | 1.1 s |
| B. HDBSCAN seul | min_cluster_size=4 | 44 | 7 | 55.1% | 0.411 | 0.6 s |
| C. BERTopic | UMAP + HDBSCAN + c-TF-IDF (config/clustering.yaml) | 93 | 7 | 12.9% | 0.186 | 62.3 s |

## Les 5 plus gros thèmes de chaque approche

### A. KMeans

* championnat / afrique / finale (123 articles)
* retraites / data / travail (92 articles)
* mouvement / grève / 1er (81 articles)
* chili / bassin / petit (77 articles)
* brigitte / frère / trogneux (65 articles)

### B. HDBSCAN seul

* droite / espagne / législatives (72 articles)
* sud / afrique / championnat (57 articles)
* sarkozy / nicolas / libyen (49 articles)
* présidentielle / lisnard / david (21 articles)
* bielle / biarrey / louis (14 articles)

### C. BERTopic

* droite / espagne / extrême droite (73 articles)
* sarkozy / nicolas sarkozy / nicolas (57 articles)
* noël / marché / marché noël (32 articles)
* accident / produit / collision (21 articles)
* monaco / as monaco / ol (21 articles)

