# Métriques d'évaluation, run par run

Trace de l'évaluation automatique du modèle de regroupement (TD 6, compétence C7.4). Une ligne par run du pipeline, lue dans la table `runs_clustering`. Les seuils sont dans `config/evaluation.yaml` : bruit HDBSCAN ≤ 35 %, au moins 10 thèmes affichés, alerte de dérive si la même alerte tombe 2 jours de suite (le reste des seuils est dans le fichier).

## Lecture

- **Silhouette** : mesure interne, calculée sur les articles rangés uniquement. Elle ne se compare pas d'un modèle à l'autre ni d'un ensemble d'articles à l'autre (voir `docs/mlops.md` §9). Elle sert ici à suivre la **dérive d'une même version dans le temps**.
- **Bruit** : part des articles que HDBSCAN laisse sans sujet (étiquette -1). Ce n'est pas la part « hors édition » (articles hors des 15 thèmes affichés).
- **Deux lignes à la même seconde** : deux versions du modèle évaluées sur la même entrée (version candidate et version en service).
- **Runs sans version** : avant la mise en place du registre (versions 1.x).
- **Fenêtre** : articles des dernières 24 h, donc le nombre d'articles varie avec la collecte.

## Runs

| Date (Paris) | Version | Articles | Thèmes | Bruit | Silhouette | Verdict |
|---|---|---|---|---|---|---|
| 30/11 18:51 | sans registre | 1045 | 99 | 17.2 % | 0.161 | n/a |
| 30/11 19:00 | sans registre | 1050 | 95 | 15.2 % | 0.156 | n/a |
| 30/11 19:08 | sans registre | 1075 | 89 | 13.7 % | 0.187 | n/a |
| 30/11 19:30 | sans registre | 1096 | 103 | 12.7 % | 0.148 | n/a |
| 30/11 19:32 | sans registre | 1102 | 104 | 12.7 % | 0.165 | n/a |
| 30/11 20:00 | sans registre | 1121 | 105 | 13.7 % | 0.168 | n/a |
| 01/12 09:18 | sans registre | 1128 | 111 | 14.1 % | 0.159 | n/a |
| 01/12 09:19 | sans registre | 1128 | 111 | 14.1 % | 0.159 | n/a |
| 01/12 09:19 | sans registre | 1129 | 106 | 14.5 % | 0.175 | n/a |
| 01/12 09:30 | sans registre | 1128 | 110 | 16.2 % | 0.167 | n/a |
| 01/12 10:00 | sans registre | 1122 | 113 | 17.7 % | 0.168 | n/a |
| 01/12 10:41 | 1.1.0 | 1137 | 112 | 15.7 % | 0.171 | accepte |
| 01/12 10:43 | 1.1.0 | 1139 | 112 | 11.0 % | 0.153 | accepte |
| 01/12 10:45 | 1.1.0 | 1141 | 118 | 14.9 % | 0.167 | accepte |
| 01/12 10:45 | 1.2.0 | 1141 | 88 | 14.0 % | 0.157 | accepte |
| 01/12 11:00 | 1.1.0 | 1133 | 118 | 10.5 % | 0.163 | accepte |
| 01/12 11:09 | 1.1.0 | 1148 | 117 | 13.6 % | 0.162 | accepte |
| 01/12 11:09 | 1.3.0 | 1148 | 84 | 16.9 % | 0.158 | accepte |
| 01/12 11:30 | 1.1.0 | 1151 | 111 | 13.2 % | 0.164 | accepte |
| 01/12 12:00 | 1.1.0 | 1152 | 114 | 13.8 % | 0.173 | accepte |
| 01/12 12:30 | 1.1.0 | 1176 | 115 | 12.8 % | 0.175 | accepte |
| 01/12 12:30 | 2.1.0 | 1176 | 115 | 12.8 % | 0.175 | accepte |
| 01/12 13:25 | 2.1.0 | 1198 | 122 | 13.3 % | 0.169 | accepte |
| 01/12 13:30 | 2.1.0 | 1196 | 115 | 12.0 % | 0.161 | accepte |
| 01/12 13:32 | 2.1.0 | 1199 | 112 | 12.9 % | 0.158 | accepte |
| 01/12 13:32 | 2.1.1 | 1199 | 112 | 12.9 % | 0.158 | accepte |
| 01/12 13:37 | 2.1.1 | 1203 | 109 | 13.4 % | 0.170 | accepte |
| 01/12 13:37 | 2.2.0 | 1203 | 109 | 13.4 % | 0.170 | accepte |
| 01/12 14:00 | 2.1.1 | 1202 | 101 | 11.8 % | 0.159 | accepte |
| 01/12 14:30 | 2.1.1 | 1212 | 110 | 13.0 % | 0.164 | accepte |
| 01/12 14:30 | 3.0.0 | 1212 | 110 | 13.0 % | 0.164 | accepte |
| 01/12 14:44 | 3.0.0 | 1209 | 109 | 10.7 % | 0.184 | accepte |
| 01/12 15:00 | 3.0.0 | 1201 | 107 | 14.9 % | 0.179 | accepte |
| 01/12 15:00 | 3.1.0 | 1201 | 107 | 14.9 % | 0.179 | accepte |
| 01/12 15:05 | 3.1.0 | 1204 | 102 | 14.2 % | 0.175 | accepte |
| 01/12 15:30 | 3.1.0 | 1200 | 115 | 15.1 % | 0.173 | accepte |
| 01/12 16:01 | 3.1.0 | 1201 | 104 | 12.5 % | 0.186 | accepte |
| 01/12 16:30 | 3.1.0 | 1199 | 110 | 14.3 % | 0.200 | accepte |
| 01/12 17:00 | 3.1.0 | 1218 | 108 | 13.1 % | 0.173 | accepte |
| 01/12 18:46 | 3.1.0 | 1246 | 112 | 14.5 % | 0.198 | accepte |
| 01/12 18:47 | 3.1.0 | 1246 | 113 | 13.8 % | 0.182 | accepte |
| 01/12 19:00 | 3.1.0 | 1237 | 106 | 11.8 % | 0.190 | accepte |
| 01/12 19:30 | 3.1.0 | 1254 | 116 | 15.6 % | 0.196 | accepte |
| 01/12 19:45 | 3.1.0 | 1238 | 112 | 14.5 % | 0.193 | accepte |
| 01/12 19:45 | 3.2.0 | 1238 | 112 | 14.5 % | 0.193 | accepte |
| 01/12 20:20 | 3.2.0 | 1272 | 119 | 15.3 % | 0.183 | accepte |
| 01/12 20:30 | 3.2.0 | 1273 | 121 | 14.9 % | 0.190 | accepte |
| 02/12 20:44 | 3.2.0 | 649 | 66 | 14.3 % | 0.156 | accepte |
| 02/12 20:45 | 3.2.0 | 654 | 68 | 15.4 % | 0.174 | accepte |
| 02/12 20:46 | 3.2.0 | 655 | 69 | 14.8 % | 0.179 | accepte |
| 02/12 21:00 | 3.2.0 | 668 | 73 | 10.9 % | 0.159 | accepte |

## Notes

- **Trou du 01/12 20 h 30 au 02/12 20 h 44 (heure de Paris)** : la machine qui héberge Docker était éteinte, donc aucun passage de collecte ni de regroupement. Les premiers runs du 02/12 portent sur ~650 articles (contre ~1270 la veille) : ce n'est pas une dérive du modèle, c'est une fenêtre de 24 h à moitié remplie. Leurs silhouettes et leurs nombres de thèmes ne se comparent pas à ceux du 01/12.
- **Pourquoi pas de rattrapage** : le DAG est en `catchup=False`. Les passages manqués ne sont pas rejoués, mais les articles encore présents dans les flux sont repris au passage suivant.
- **Limite connue** : tant que la collecte tourne sur un poste personnel, ce type de trou peut se reproduire. En production, l'hébergement sur une VM (infrastructure fournie plus tard) le supprime.
- **Comparaison 01/12 – 02/12 (version 3.2.0)** : bruit identique (14,9 %), silhouette moyenne 0,189 contre 0,170. La baisse coïncide avec une fenêtre à moitié remplie (653 articles contre 1261, PC éteint la nuit) ; on ne peut pas conclure à une dérive du modèle. À refaire une fois la collecte revenue à un volume normal.

## Définition exacte des métriques

- **Silhouette** (`silhouette_score`, distance cosinus) : calculée sur les vecteurs d'embedding MiniLM (384 dimensions) du cache, **pas** sur l'espace réduit par UMAP, avec les étiquettes finales de BERTopic. Les articles en bruit (étiquette -1) sont exclus du calcul. Elle est calculée après le regroupement et **avant** le filtre de cohésion et la sélection des 15 thèmes affichés : elle porte sur tous les sujets trouvés, pas sur l'édition. Valeurs basses attendues (~0,15 à 0,20) puisque HDBSCAN groupe dans l'espace UMAP et que la silhouette juge dans l'espace d'origine.
- **Bruit** : part des articles d'étiquette -1.
- **Silhouette sur l'édition affichée** (mesure ponctuelle, `scripts/mesure_affiches.py`) : 0,328 sur les 15 thèmes affichés, couverture 28,4 %. Mesure différente, non comparable à la colonne `silhouette` de `runs_clustering`.
