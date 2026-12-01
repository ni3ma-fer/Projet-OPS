# POC — regrouper les articles par actualité : quelle méthode, quel seuil, quelle confiance ?

> TD 6 · 01/12/2026 · Script : `scripts/poc_actualites.py` · Résultats bruts :
> `data/poc_actualites.json` (non versionné, se régénère avec le script)

## La question

La version 3.0.0 regroupe les articles qui racontent la même histoire (MiniLM, regroupement
hiérarchique, seuil 0,40). Ce seuil avait été choisi à l'œil, sur trois journées. Ce POC
répond à trois questions avec des chiffres :

1. Quelle méthode met le mieux ensemble les articles d'une même histoire, et à quel seuil ?
2. L'écart avec la 3.0.0 est-il réel, ou dû au hasard de l'échantillon ?
3. Peut-on dire, pour chaque actualité publiée, à quel point on est sûr de son regroupement ?

## Le jeu de test : 180 paires annotées

* **Fenêtre :** les 24 h avant le run `cluster_20261201T133603Z` (945 articles au moment du
  tirage, 961 au moment du POC, car des articles en retard sont arrivés depuis).
* **Tirage :** 30 paires d'articles par tranche de similarité MiniLM (0,20–0,45, 0,45–0,55,
  0,55–0,62, 0,62–0,70, 0,70–0,80, 0,80–1). On a donc autant de cas difficiles (similarité
  moyenne) que de cas faciles. Script : `scripts/tirer_paires.py`.
* **Annotation :** pour chaque paire, `1` si les deux articles parlent du même fait
  d'actualité (réactions et analyses de ce fait comprises), `0` sinon. Exemples :
  * « Sarkozy se pourvoit en cassation » et « éditorial sur la condamnation de Sarkozy » : 1 ;
  * « condamnation de Sarkozy (affaire libyenne) » et « l'autre procès qui l'attend en 2027 » : 0 ;
  * « Kiev bombardée » et « les pertes russes » : 0 (même guerre, deux faits).
* **Résultat :** 74 paires « même histoire », 106 « histoires différentes ».
* Le fichier `evaluation/paires-annotees.csv` ne contient que les identifiants et
  l'étiquette. Les titres, pour relire, sont dans `data/paires_a_annoter.csv`.

**À faire par l'équipe :** cette première annotation est provisoire. Chaque membre relit les
180 paires de `data/paires_a_annoter.csv`, et on relance le POC. Si deux d'entre nous ne sont
pas d'accord sur une paire, c'est qu'elle est ambiguë : on en discute et on fixe la règle.

## Comment on mesure

Pour chaque méthode et chaque seuil, on regroupe **les 961 articles** de la fenêtre. La
méthode dit « même histoire » quand les deux articles d'une paire finissent dans le même
groupe. On compare ensuite à l'annotation :

* **précision :** parmi les paires que la méthode met ensemble, la part qui raconte vraiment la
  même histoire. Une précision basse veut dire qu'elle mélange des histoires ;
* **rappel :** parmi les paires « même histoire », la part qu'elle met ensemble. Un rappel bas
  veut dire qu'elle coupe une histoire en morceaux ;
* **F1 :** la moyenne harmonique des deux, qui sert à classer les méthodes.

**Intervalles de confiance à 95 % :** on retire 1 000 fois 180 paires au hasard (avec remise)
parmi les 180, puis on recalcule les scores à chaque fois (bootstrap). L'intervalle contient
95 % des valeurs obtenues. Plus il est large, moins le chiffre est sûr. Avec 180 paires, un F1
est connu à ± 0,05 environ.

## Résultats

### Le seuil de distance, méthode par méthode

| Méthode | Seuil | Précision | Rappel | F1 [IC 95 %] |
|---|---|---|---|---|
| **A. MiniLM (3.0.0)** | 0,35 | 0,91 | 0,85 | 0,88 [0,82–0,94] |
| | **0,40 (3.0.0)** | 0,88 | 0,91 | **0,89 [0,84–0,94]** |
| | 0,45 | 0,77 | 0,96 | 0,86 [0,79–0,91] |
| | 0,55 | 0,68 | 0,96 | 0,80 [0,73–0,86] |
| **B. E5-base** | 0,11 | 0,94 | 0,82 | 0,88 [0,81–0,93] |
| | 0,12 | 0,93 | 0,95 | 0,94 [0,90–0,97] |
| | **0,13 (retenu)** | 0,91 | 0,97 | **0,94 [0,89–0,98]** |
| | 0,14 | 0,89 | 0,99 | 0,94 [0,89–0,97] |
| | 0,16 | 0,75 | 1,00 | 0,86 [0,79–0,90] |
| | 0,20 | 0,44 | 1,00 | 0,61 [0,53–0,68] |
| **C. MiniLM + noms propres** (poids 0,3) | 0,55 | 0,88 | 0,91 | 0,89 [0,84–0,94] |
| **D. E5 + noms propres** (poids 0,3) | 0,35 | 0,92 | 0,88 | 0,90 [0,84–0,94] |
| **E. E5 + fusion des groupes** (0,75, 2 noms propres communs) | 0,13 | 0,88 | 0,99 | 0,93 [0,88–0,97] |

(Toutes les lignes, avec les intervalles de la précision et du rappel : `data/poc_actualites.json`.)

**Ce qu'on en tire :**

* **E5 fait mieux que MiniLM** (0,94 contre 0,89). Il garde la précision (0,91) et retrouve
  presque toutes les paires « même histoire » (0,97). À précision égale (0,91), MiniLM ne
  retrouve que 85 % de ces paires (seuil 0,35).
* **E5 a sa propre échelle.** Ses vecteurs sont tous très proches les uns des autres
  (cosinus entre 0,75 et 1). Son seuil utile est donc petit (0,12 à 0,14) et étroit : à 0,16,
  la précision tombe à 0,75. On prend 0,13, au milieu du plateau.
* **Les noms propres n'aident pas.** Mélanger le cosinus avec les noms propres partagés
  (Sánchez, Riner…) donne au mieux le même F1 que sans (C : 0,89 ; D : 0,90 contre 0,94 pour
  E5 seul). Notre extraction est simple, basée sur les majuscules : elle ramène aussi
  « Présidentielle » ou « Guerre », qui relient des histoires différentes.
* **La fusion des groupes n'aide pas.** Avec E5, le rappel est déjà de 0,97 : il reste peu
  d'histoires coupées en deux à recoller, et la fusion fait perdre de la précision
  (0,88 au lieu de 0,91).

### L'écart avec la 3.0.0 est-il réel ?

On compare E5 (0,13) et MiniLM (0,40) **sur les mêmes tirages** de paires (bootstrap apparié) :

| | Valeur |
|---|---|
| écart de F1 (E5 − MiniLM) | **+0,048** |
| intervalle de confiance à 95 % de l'écart | [−0,003 ; +0,103] |
| part des tirages où E5 fait mieux | **96 %** |

**Lecture honnête :** E5 fait mieux dans 96 % des tirages. L'intervalle touche tout juste
zéro, donc l'écart n'est pas « significatif à 95 % » au sens strict. Avec 180 paires, c'est la
limite de ce qu'on peut affirmer. Pour trancher, il faut plus de paires : avec 400, l'intervalle
serait environ 1,5 fois plus étroit.

On adopte quand même E5 : aucun indicateur ne va dans l'autre sens, les actualités se lisent
mieux (voir plus bas), et le coût reste raisonnable : le modèle est environ 2 fois plus gros
que MiniLM, mais grâce au cache, seuls les nouveaux articles sont vectorisés à chaque run.

### Le score de confiance de chaque actualité

**Idée :** si on connaît, pour deux articles, la probabilité qu'ils racontent la même histoire,
alors la confiance dans une actualité est la moyenne de cette probabilité sur toutes ses
paires d'articles.

**Probabilité « même histoire » :** une régression logistique sur les 180 paires annotées, à
partir du seul cosinus E5 :

> P(même histoire) = 1 / (1 + exp(−(105,75 × cosinus − 93,31)))
> Elle vaut 50 % à cosinus 0,882, 5 % sous 0,85, 95 % au-dessus de 0,91.

**Est-elle fiable ?** On la vérifie en validation croisée (5 plis : chaque paire est prédite
par un modèle qui ne l'a pas vue à l'entraînement) :

| Probabilité prédite | Paires | Prédit en moyenne | Réellement « même histoire » |
|---|---:|---:|---:|
| 0 – 0,25 | 101 | 4 % | 3 % |
| 0,25 – 0,50 | 6 | 37 % | 83 % |
| 0,50 – 0,75 | 6 | 62 % | 50 % |
| 0,75 – 0,90 | 14 | 82 % | 93 % |
| 0,90 – 1 | 53 | 98 % | 94 % |

Aux deux bouts, là où sont 154 paires sur 180, la probabilité dit vrai à quelques points près.
Au milieu, il n'y a que 12 paires : la courbe y est imprécise.

**Seuils de confiance :** haute ≥ 0,90, moyenne ≥ 0,75, sinon faible. On les vérifie sur les
paires annotées qui tombent dans une même actualité publiée :

| Confiance de l'actualité | Paires annotées justes |
|---|---|
| haute | **31 / 31** |
| moyenne | 23 / 26 (88 %) |
| faible | 12 / 14 (86 %) |

Une actualité de confiance « faible » n'est pas forcément fausse. C'est souvent une grosse
histoire à plusieurs angles : la grève du 1er décembre réunit des articles locaux de
plusieurs villes, et l'Espagne mêle le résultat, les alliances et les réactions en Europe.
Les articles se ressemblent moins deux à deux, donc la probabilité moyenne baisse. Le badge
dit au lecteur, et à nous : « vérifier ce regroupement en premier ».

### Le réglage retenu sur trois journées

| Fenêtre | Articles | Groupes repris par ≥ 3 sources | Actualités publiées | Plus grosse | Confiance moyenne | haute / moyenne / faible |
|---|---:|---:|---:|---:|---:|---|
| 29/11 (jour creux) | 287 | 14 | 14 | 5,9 % | 0,81 | 7 / 3 / 4 |
| 30/11 | 858 | 45 | 20 | 6,9 % | 0,80 | 8 / 4 / 8 |
| 01/12 | 961 | 57 | 20 | 3,3 % | 0,85 | 11 / 4 / 5 |

On reste dans la fourchette demandée (10 à 20 actualités), même le jour creux.

## Ce qui est passé en production (version 3.1.0)

| Paramètre | 3.0.0 | 3.1.0 | Pourquoi |
|---|---|---|---|
| modèle d'embedding | MiniLM-L12 | **multilingual-e5-base** | F1 0,94 contre 0,89 |
| seuil de distance | 0,40 | **0,13** | milieu du plateau 0,12–0,14 d'E5 |
| noms propres, fusion | — | **non utilisés** | pas de gain mesuré (le code reste, testé) |
| titre de l'actualité | titre de l'article le plus central | **titre de une** : sans « EN DIRECT », sans préfixe de lieu (« Savoie. ») ni de rubrique | lisibilité |
| confiance | — | **score + niveau** haute / moyenne / faible | ce POC |
| suivi d'un run à l'autre | — | **même identifiant** si l'actualité continue | la liste ne repart plus de zéro |

Nouveau seuil dans `config/evaluation.yaml` : `confiance_moyenne_min: 0.65`, bloquant, avec une
surveillance à 0,75. Il ne s'applique qu'aux versions qui calculent la confiance, donc un retour
arrière vers la 3.0.0 reste évaluable.

Circuit suivi le 01/12 à 14 h 16 UTC :

1. La CI locale, sur le jeu du 30/11 régénéré avec E5, rend `ACCEPTE` : 20 actualités,
   confiance moyenne 0,80.
2. Le pipeline enregistre la 3.1.0 comme candidate, puis fait tourner la 3.0.0 et la 3.1.0 sur
   la même fenêtre (946 articles) : les deux sont `accepte`, et la 3.1.0 a une confiance
   moyenne de 0,86.
3. La 3.1.0 est promue et ses 20 actualités sont publiées.

**Version 3.2.0 (même jour, 14 h 37 UTC) :** seul changement, `nb_max` passe de 20 à 15, à la
demande de l'équipe. La liste est plus courte et garde les histoires les plus reprises. La CI
(jeu du 30/11) rend `ACCEPTE` avec 15 actualités et une confiance moyenne de 0,77. En réel, sur
980 articles, la 3.1.0 et la 3.2.0 sont toutes les deux `accepte` (confiance moyenne 0,81 et
0,84) et la 3.2.0 est promue.

## Limites du POC

* **Annotation provisoire, une seule journée.** Les 180 paires ont été annotées pendant la
  préparation du POC et n'ont pas encore été relues par l'équipe. Il faut cette relecture, et
  des paires d'autres jours.
* **Le tirage est fait par tranches de similarité MiniLM.** Le jeu sur-représente les cas
  difficiles, et il a été tiré avec l'ancien modèle. Les scores servent à comparer les
  méthodes entre elles, pas à donner un taux d'erreur sur une journée réelle (où la grande
  majorité des paires sont faciles et « différentes »).
* **La mesure porte sur les paires, pas sur le classement.** Elle ne dit pas si les 20
  actualités retenues sont « les bonnes », seulement si les articles sont bien groupés.
* **La probabilité « même histoire » est calibrée pour E5.** Si on change de modèle, il faut
  réajuster `a` et `b`, en relançant le script.

## Relancer le POC

```powershell
docker cp scripts/poc_actualites.py gazette-airflow:/opt/airflow/scripts/poc_actualites.py
docker cp evaluation/paires-annotees.csv gazette-airflow:/opt/airflow/evaluation/paires-annotees.csv
docker exec -w /opt/airflow gazette-airflow python /opt/airflow/scripts/poc_actualites.py
```
