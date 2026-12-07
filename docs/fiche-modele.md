# Fiche modèle — regroupement thématique de la gazette

> TD 6 · Mise à jour : 01/12/2026 (version 3.2.0) · Version en service : voir `SELECT * FROM version_en_service;`

## Ce que fait le modèle

Chaque passage du pipeline (toutes les 30 min), il range les articles propres des dernières
24 h **par sujet d'actualité**, nomme chaque sujet par ses mots-clés et lui associe un titre
lisible (le titre de l'article le plus central du sujet, depuis la 3.2.0). Depuis la version 3,
les **thèmes du jour sont les 15 plus gros sujets cohésifs** trouvés par le regroupement (un sujet
dont les articles se ressemblent trop peu, un fourre-tout, est écarté) ; les autres restent des
« autres sujets » (voir `docs/mlops.md`, section 8). La gazette se lit thème →
articles, et la gazette du TD 7 se construit à partir de ces thèmes. Aucun thème n'est écrit
à l'avance : ils changent chaque matin avec les articles.

Le modèle ne résume pas les articles, ne génère pas de texte et ne classe pas les articles dans
des rubriques fixées à l'avance : les thèmes sont découverts chaque jour à partir des données.

| Étape | Outil | Paramètres (`config/clustering.yaml`) |
|---|---|---|
| Vectoriser titre + extrait | `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions, CPU) | `embeddings.modele` |
| Réduire les dimensions | UMAP, distance cosinus, graine 42 | `umap.*` |
| Regrouper | HDBSCAN : trouve le nombre de thèmes, accepte le bruit | `hdbscan.*` |
| Nommer | c-TF-IDF (BERTopic) avec mots vides français | `vectorizer.*` |
| Titrer (3.2.0) | titre de l'article le plus proche du centre du sujet, préfixes retirés (pas de LLM) | aucun |
| Choisir les thèmes affichés (v3) | les plus gros sujets du jour dont la cohésion est assez haute | `affichage.nb_themes`, `affichage.cohesion_min` |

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
| `nb_themes_affiches` (v3) | thèmes dans l'édition, fourre-tout écartés | ≥ 10 | — | 15 (01/12) |
| `cohesion` (v3.1) | ressemblance moyenne des articles d'un sujet avec son centre | filtre d'affichage ≥ 0,68 | — | 0,70 à 0,89 sur les 15 thèmes (01/12) |
| relecture humaine | sur 10 articles tirés au hasard, combien sont dans le bon thème | ≥ 70 % (demande une revue) | — | 5/10 en 3.0.0, 7/10 en 3.1.0 (`relectures`) |

Les seuils sont dans `config/evaluation.yaml`. Le verdict de chaque run est enregistré dans
`runs_clustering.verdict` :

* `accepte` : les thèmes sont publiés ;
* `recale` : un seuil bloquant est franchi, les thèmes ne sont pas publiés (ceux d'avant restent) ;
* `revue` : la même alerte de dérive revient deux jours de suite, les thèmes sont publiés et un
  humain doit regarder.

## Limites connues

Elles viennent des relectures du 30/11 et du 01/12 (`docs/mlops.md`, sections 4 et 4 bis) :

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

* **Noms en mots-clés (v3)** : `sarkozy / libyen / nicolas`, pas « Justice ». Lisible, mais moins
  propre qu'une rubrique. La 3.2.0 ajoute un titre d'article par thème.
* **Un titre peut paraître trop précis pour un thème large** (3 cas sur 15 le 01/12 : un décès
  célèbre pour un groupe de décès, un cambriolage, un accident). Le titre est toujours celui d'un
  vrai article du thème (vérifié : 0 sans correspondance sur 15), mais il ne résume pas tout le
  groupe : l'édition doit afficher les mots-clés avec lui.
* **Fourre-tout résiduels** : la cohésion (≥ 0,68) écarte les plus évidents, pas tous
  (`octogénaire / malade / femme`, 0,721). Relecture de 10 articles : 7 bien placés en 3.1.0
  contre 5 en 3.0.0, soit 70 %, juste au seuil, sur un échantillon petit.
* **Seuil de cohésion calibré sur un seul jour** (le 01/12) : à revérifier chaque jour avec
  `scripts/diag_cohesion.py`.
* **Des sujets larges (prix, Noël) peuvent disparaître** de l'édition si leur cohésion est basse.
* **Un même événement sur plusieurs sujets** (la présidentielle 2027, l'affaire Sarkozy) : il
  occupe plusieurs places dans les 15 thèmes affichés.
* **Le plafond de 15 est un choix de lisibilité** : un sujet réel mais petit n'apparaît pas
  dans l'édition ; on le règle par une PR (`affichage.nb_themes`).
* Les versions 2.x rangeaient les sujets dans une liste fixe de grands thèmes ; elle a été
  abandonnée (c'était de la classification).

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

## Historique des métriques

Les métriques de chaque run (articles, thèmes, bruit, silhouette, verdict) sont réunies, avec leur définition exacte, dans [metriques.md](metriques.md).
