# Fiche modèle — les actualités du jour de la gazette

> TD 6 · Mise à jour : 01/12/2026 · Version en service : voir `SELECT * FROM version_en_service;`

## Ce que fait le modèle

Chaque passage du pipeline (toutes les 30 min), il prend les articles propres des dernières
24 h et en sort **les 15 actualités du jour** (au plus ; 10 au minimum) : chaque actualité est un groupe d'articles
qui racontent la **même histoire**, repris par plusieurs sources (« Législatives en Espagne :
la droite gagne, Sánchez perd »). Elle est nommée par le titre de son article le plus central.
Depuis la version 3.0.0, c'est un regroupement par événement, pas une classification dans des
rubriques (voir `docs/mlops.md`, section 9). La gazette du TD 7 se construit à partir de ces
actualités.

Le modèle ne résume pas les articles et ne génère pas de texte. Les actualités sont découvertes
chaque jour à partir des données ; aucune liste n'est fixée à l'avance.

| Étape | Outil | Paramètres (`config/clustering.yaml`) |
|---|---|---|
| Vectoriser titre + extrait | `intfloat/multilingual-e5-base` (768 dimensions, CPU) depuis la 3.1.0 ; MiniLM-L12 avant | `embeddings.modele` |
| Regrouper par histoire | regroupement hiérarchique, cosinus, lien moyen, coupé à 0,13 (E5 ; 0,40 avec MiniLM) | `actualites.seuil_distance` |
| Garder ce qui est repris | ≥ 3 articles de ≥ 3 sources différentes | `actualites.min_articles`, `actualites.min_sources` |
| Classer et couper | par nombre de sources puis d'articles, les 15 premières (20 jusqu'à la 3.1.0) | `actualites.nb_max` |
| Nommer | titre de une (parmi les 5 articles les plus centraux, sans « EN DIRECT » ni préfixe) + mots-clés c-TF-IDF | `actualites.titre_de_une`, `vectorizer.*` |
| Dire la confiance | probabilité « même histoire » (logistique sur paires annotées), moyennée sur l'actualité : haute / moyenne / faible | `actualites.confiance` |

Versions précédentes, toujours exécutables en cas de retour arrière : 1.x (BERTopic : UMAP +
HDBSCAN, ~85 sujets) et 2.x (les mêmes sujets rangés dans 13 grands thèmes + Divers).

Pas d'entraînement ni de fine-tuning : le modèle d'embedding est pré-entraîné. Ce qui change
d'une version à l'autre, ce sont les paramètres du regroupement et du nommage.

## Données

* **Entrée :** `articles_propres` des 24 dernières heures (titre, extrait de 300 caractères au
  plus, source), soit 900 à 1 100 articles par jour sur 24 sources. Pas de texte intégral, pas
  de donnée personnelle (voir `docs/donnees.md`).
* **Cache :** les vecteurs sont dans la table `embeddings`, avec le modèle et la version de la
  bibliothèque qui les a calculés. Un article n'est vectorisé qu'une fois.
* **Jeu d'évaluation de la CI :** `evaluation/jeu-reference.npz`, une journée entière (la
  veille de la PR). Il contient les identifiants, les vecteurs et la source de chaque article,
  aucun texte d'article.

## Métriques et seuils

Mesure de la qualité du regroupement lui-même (précision, rappel, F1 sur 180 paires annotées, avec
intervalles de confiance) : `docs/poc-actualites.md`. Version 3.1.0 : F1 0,94 [0,89–0,98].

Il n'y a pas de vérité terrain (personne ne dit quels sont les « vrais » thèmes du jour). On
s'appuie donc sur des métriques internes, des garde-fous et une relecture humaine.

Seuils de la version 3 (`seuils_actualites`) :

| Métrique | Ce qu'elle dit | Seuil bloquant | Surveillance (dérive) | Run du 01/12 (945 articles) |
|---|---|---|---|---|
| `nb_themes` | nombre d'actualités | 10 à 20 | ±30 % de la médiane des 7 jours | 15 (3.2.0) |
| `plus_gros_theme` | part des articles dans la plus grosse actualité | ≤ 10 % | ≤ 8 % | 3,4 % |
| `cohesion_min` | similarité moyenne au centre, pour l'actualité la moins soudée | ≥ 0,75 | ≥ 0,80 | 0,83 (MiniLM) ; 0,94 (E5) |
| `confiance_moyenne` (3.1.0) | moyenne des scores de confiance des actualités | ≥ 0,65 | ≥ 0,75 | 0,86 |
| `silhouette` | séparation des actualités (cosinus) | ≥ 0,05 | — | 0,52 |
| `nb_articles` | taille de l'entrée | ≥ 50 | — | 945 |
| relecture humaine | sur 10 articles tirés au hasard, combien sont dans la bonne actualité | ≥ 70 % (demande une revue) | — | voir `relectures` |

`part_bruit` (75 % le 01/12) n'est pas un seuil en v3 : les articles peu repris restent hors
des actualités, c'est voulu. Les versions 1.x et 2.x gardent leurs seuils (`seuils` :
10 à 250 sujets, bruit ≤ 35 %, plus gros sujet ≤ 15 %, grands thèmes 8 à 16, Divers ≤ 20 %).

Les seuils sont dans `config/evaluation.yaml`. Le verdict de chaque run est enregistré dans
`runs_clustering.verdict` :

* `accepte` : les thèmes sont publiés ;
* `recale` : un seuil bloquant est franchi, les thèmes ne sont pas publiés (ceux d'avant restent) ;
* `revue` : la même alerte de dérive revient deux jours de suite, les thèmes sont publiés et un
  humain doit regarder.

## Limites connues

Version 3 (détail dans `docs/mlops.md`, section 9) :

* **Une grosse histoire peut se couper en deux actualités** (deux angles de la présidentielle
  2027) ; à l'inverse, au-delà du seuil 0,40, des faits différents fusionnent.
* **Le classement favorise ce qui est repris partout** : un fait régional couvert par une seule
  source n'entre pas dans la liste.
* **La liste bouge dans la journée** (fenêtre glissante de 24 h, run toutes les 30 min).
* **Le seuil 0,40 vient de trois journées** : à revoir avec plus d'historique.
* **Titres courts, extraits parfois vides** : un vecteur faible peut laisser un article hors de
  son actualité.
* **Le jeu de la CI vieillit** : il ne représente qu'une journée. Il faut le régénérer dans la PR
  si le modèle d'embedding change, ou s'il a plus de 7 jours.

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
