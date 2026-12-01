# Fiche modèle — regroupement thématique de la gazette

> TD 6 · Mise à jour : 01/12/2026 · Version en service : voir `SELECT * FROM version_en_service;`

## Ce que fait le modèle

Chaque passage du pipeline (toutes les 30 min), il range les articles propres des dernières
24 h **par sujet d'actualité** et nomme chaque sujet par ses mots-clés. Depuis la version 2,
les ~85 sujets sont rangés dans **14 grands thèmes** (13 d'une liste fixe + « Divers ») :
la gazette se lit grand thème → sujets → articles (voir `docs/mlops.md`, section 8). La gazette du TD 7 se
construit à partir de ces thèmes.

Le modèle ne résume pas les articles, ne génère pas de texte et ne classe pas les articles dans
des rubriques fixées à l'avance : les thèmes sont découverts chaque jour à partir des données.

| Étape | Outil | Paramètres (`config/clustering.yaml`) |
|---|---|---|
| Vectoriser titre + extrait | `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions, CPU) | `embeddings.modele` |
| Réduire les dimensions | UMAP, distance cosinus, graine 42 | `umap.*` |
| Regrouper | HDBSCAN : trouve le nombre de thèmes, accepte le bruit | `hdbscan.*` |
| Nommer | c-TF-IDF (BERTopic) avec mots vides français | `vectorizer.*` |
| Ranger dans un grand thème (v2) | sujet → grand thème le plus proche d'une liste fixe de 13, « Divers » sous 0,30 | `grands_themes.*`, `config/grands_themes.yaml` |

Pas d'entraînement ni de fine-tuning : le modèle d'embedding est pré-entraîné. Ce qui change
d'une version à l'autre, ce sont les paramètres du regroupement et du nommage.

## Données

* **Entrée :** `articles_propres` des 24 dernières heures (titre, extrait de 300 caractères au
  plus, source), soit 900 à 1 100 articles par jour sur 24 sources. Pas de texte intégral, pas
  de donnée personnelle (voir `docs/donnees.md`).
* **Cache :** les vecteurs sont dans la table `embeddings`, avec le modèle et la version de la
  bibliothèque qui les a calculés. Un article n'est vectorisé qu'une fois.
* **Jeu d'évaluation de la CI :** `evaluation/jeu-reference.npz`, une journée entière (la
  veille de la PR). Il contient des identifiants et des vecteurs, aucun texte d'article.

## Métriques et seuils

Il n'y a pas de vérité terrain (personne ne dit quels sont les « vrais » thèmes du jour). On
s'appuie donc sur des métriques internes, des garde-fous et une relecture humaine.

| Métrique | Ce qu'elle dit | Seuil bloquant | Surveillance (dérive) | Run de référence 30/11 |
|---|---|---|---|---|
| `nb_themes` | nombre de sujets trouvés | 10 à 250 | ±50 % de la médiane des 7 jours | 89 |
| `part_bruit` | articles rangés dans aucun thème | ≤ 35 % | ≤ 20 % | 13,7 % |
| `plus_gros_theme` | part des articles du plus gros thème | ≤ 15 % | ≤ 10 % | 6,8 % |
| `silhouette` | séparation des thèmes (cosinus, hors bruit) | ≥ 0,05 | ≥ 0,15 | 0,187 |
| `nb_articles` | taille de l'entrée | ≥ 50 | — | 1 075 |
| `nb_grands_themes` (v2) | grands thèmes non vides | 8 à 16 | — | 14 (01/12) |
| `plus_gros_grand_theme` (v2) | part du plus gros grand thème | ≤ 35 % | ≤ 25 % | 16,2 % (01/12) |
| `part_divers` (v2) | sujets loin de tous les grands thèmes | ≤ 20 % | ≤ 10 % | 2,9 % (01/12) |
| relecture humaine | sur 10 articles tirés au hasard, combien sont dans le bon thème | ≥ 70 % (demande une revue) | — | voir `relectures` |

Les seuils sont dans `config/evaluation.yaml`. Le verdict de chaque run est enregistré dans
`runs_clustering.verdict` :

* `accepte` : les thèmes sont publiés ;
* `recale` : un seuil bloquant est franchi, les thèmes ne sont pas publiés (ceux d'avant restent) ;
* `revue` : la même alerte de dérive revient deux jours de suite, les thèmes sont publiés et un
  humain doit regarder.

## Limites connues

Elles viennent de la relecture du 30/11 (`docs/mlops.md`, section 4) :

* **Fourre-tout de faits divers locaux** (`mcdonald / portes / côte`) : l'embedding rapproche
  des articles par registre (« commerce local ») plus que par événement.
* **Un même événement coupé en deux** (le match France–Afrique du Sud d'un côté, la polémique
  Dupont de l'autre).
* **Noms redondants ou incomplets** : `sarkozy / nicolas sarkozy / nicolas`, à cause des
  bigrammes ; « législatives » absent du thème sur l'Espagne.
* **La silhouette est faible dans l'absolu** (0,15 à 0,19) : c'est normal pour des textes
  courts, mais elle ne se compare pas entre algorithmes (le bruit est exclu du calcul).
* **Une seule langue utile (français)**, des titres courts : un extrait vide affaiblit le vecteur.
* **Le jeu de la CI vieillit** : il ne représente qu'une journée. Il faut le régénérer dans la PR
  si le modèle d'embedding change, ou s'il a plus de 7 jours.

* **Grands thèmes (v2)** : un sujet mélangé hérite d'un seul grand thème ; un sujet vraiment
  nouveau tombe dans « Divers » ; les phrases d'exemple doivent rester génériques.

## Cycle de vie et responsabilités

| Décision | Qui | Comment |
|---|---|---|
| Proposer une nouvelle version | n'importe quel membre de l'équipe | PR qui modifie `config/clustering.yaml` **et** incrémente `version` |
| Valider la PR | un coéquipier relecteur + la CI `Modèle` verte | revue GitHub ; la CI évalue sur le jeu de la veille |
| Mettre en production | le pipeline, automatiquement | après le merge : candidate, puis production si le run du jour est `accepte` |
| Recaler une candidate | le pipeline | run `recale` ; la version en service continue |
| Revenir en arrière | n'importe quel membre de l'équipe, qui le signale aux autres | `python -m gazette.registre retour-arriere --par NOM --motif "..."` |
| Changer les seuils | l'équipe (Ervin, Arnaud, Naim) | PR sur `config/evaluation.yaml` |

Chaque action est tracée dans `registre_evenements` : qui, quand, de quel statut vers quel
statut, et pourquoi.
