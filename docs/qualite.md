# Qualité des données : pollueurs et règles d'exclusion

> Brouillon du TD 4, étape 1. Les règles (R01, R02…) seront ajoutées à l'étape 3.
> Source des constats : `scripts/explorer_brut.py` sur le brut du 30/11/2026 (premier passage de 9 h 31 : 650 items, 23 sources ; 686 items à 10 h).

## Constats sur le brut du 30/11

| Fait | Valeur |
|---|---|
| Items bruts / sources | 650 / 23 (Sud Ouest en échec : 403) |
| Rubrique vide | 192 (29 %), sur 7 sources : Nice-Matin, Libération, La Croix, HuffPost, Le Monde, Ouest-France, Slate |
| Dates dans le futur, titres vides, titres < 15 caractères | 0 |
| Encodage cassé (`Ã©`), HTML dans titre ou résumé, résumé vide | 0 |
| Doublons exacts de titre entre sources | 22 titres (24 après normalisation de la casse et de la ponctuation), jusqu'à ×6 |
| Doublons approximatifs (Jaccard ≥ 0,8 sur les mots) | 6 paires, dont 5 ne diffèrent que par la casse ou l'apostrophe : une seule vraie paire approximative (« Chili », 0,86) |

Conséquence : sur ces données, les règles « date future », « titre vide » et « encodage cassé » ne
rejettent rien aujourd'hui. On les garde comme garde-fous et comme contrôles de qualité (étape 6).
Sans rubrique pour 7 sources, un filtre par rubrique ne peut pas s'appliquer à tout : il faut aussi
des règles sur le titre et sur le lien.

## Articles collectés par source (30/11, 10 h)

686 items bruts, 23 sources qui ont répondu sur 24.

| Source | Items |
|---|---|
| La Dépêche du Midi | 91 |
| Midi Libre | 71 |
| L'Indépendant | 53 |
| Nice-Matin | 53 |
| Libération | 51 |
| La Croix | 43 |
| Le Figaro | 23 |
| L'Est Républicain | 22 |
| Le Journal de Saône-et-Loire | 22 |
| 20 Minutes | 21 |
| HuffPost France | 21 |
| Le Bien Public | 21 |
| Le Dauphiné Libéré | 21 |
| Le Républicain Lorrain | 21 |
| Dernières Nouvelles d'Alsace | 20 |
| L'Humanité | 20 |
| La Tribune | 20 |
| Le Monde | 20 |
| Le Progrès | 20 |
| L'Alsace | 17 |
| L'Opinion | 15 |
| Ouest-France | 13 |
| Slate.fr | 7 |

**Sources qui ont dormi ou échoué :** Sud Ouest (403 Imperva, protection anti-robots, aucun contournement). Elle est remise à zéro à 9 h 43 pour la démonstration : 1 échec à 10 h, sommeil attendu à 11 h.

## Dix pollueurs repérés

Les lignes ci-dessous sont des hypothèses tirées de 24 h de données (un seul jour, 686 items) : à revérifier après trois matins de rapports. Les pollueurs 1 et 2 sont du même type (quiz), et l'article du Figaro avec Iris Mittenaere sert à la fois d'exemple de programme TV (n° 3) et de rubrique People : on compte donc environ huit types distincts.

| # | Source | Exemple (titre ou lien) | Type | Pourquoi ça pollue | Règle envisagée |
|---|---|---|---|---|---|
| 1 | L'Est Républicain, Le Progrès, Le Bien Public… | « Quiz. Aurez-vous un sans-faute à ce questionnaire de culture générale et d'orthographe ? » (×5 sources) | Jeu | Pas une information, rubrique Magazine Lifestyle | R03_jeux : titre commençant par `Quiz` |
| 2 | Le Républicain Lorrain | « Quiz. Êtes-vous incollable sur l'actualité en Lorraine en novembre ? » | Jeu | Idem | R03_jeux |
| 3 | Le Figaro | `tvmag.lefigaro.fr/programme-tv/people/…` (Iris Mittenaere et Antoine Dupont) | Programme TV / people | Lien du site TV Mag, pas de l'actualité du jour | R02_tv : domaine `tvmag.` ou chemin `/programme-tv/` |
| 4 | L'Indépendant | « PODCAST - Nos premières impressions sur GTA VI » | Podcast | Contenu audio : résumé d'environ 220 caractères, mais non textuel | R04_format : préfixe `PODCAST` |
| 5 | La Dépêche du Midi, L'Indépendant | « VIDEO. France-Afrique du Sud : "Quelqu'un peut m'expliquer ?"… » (×4) | Vidéo | Contenu vidéo : résumé d'environ 210 caractères, mais l'article est une vidéo | R04_format : préfixe `VIDÉO`/`VIDEO` (à décider : écarter ou garder) |
| 6 | L'Est Républicain | « Photos. Haut-Doubs : le barrage du Châtelot déborde… » | Galerie photos | Contenu non textuel | R04_format : préfixe `Photos` |
| 7 | Est Républicain, Progrès, Dauphiné… | « Insolite. La tarte de la dépression tu m'étonnes… » (×6 sources, 13 items Insolite) | Insolite / buzz | Faible valeur pour une gazette de thèmes | R05_rubrique : rubrique `Insolite` (à décider) |
| 8 | Midi Libre, La Dépêche du Midi | « Axelle Red chute en plein concert… », « Vianney prend parti… » | People | Hors périmètre d'actualité | R05_rubrique : rubrique `People` |
| 9 | L'Opinion | « Cognac, whisky... Notre sélection de spiritueux pour les fêtes » (rubrique `'O2 week-end`) | Guide d'achat / lifestyle | Proche du contenu commercial | R06_lifestyle : rubrique `O2 week-end` (à vérifier) |
| 10 | Plusieurs titres d'un même groupe | « Justice. Procès de Nicolas Sarkozy : le début de la fin… » (×6 titres), « Datacenters… » (×5), « Heures creuses… » (×5, casse différente) | Doublon | Le même contenu compte six fois dans un thème | R10_doublon_exact, R11_doublon_approx |

À discuter en équipe :
- **La Tribune « Premium »** (Air & Cosmos Premium, La Tribune Dimanche Premium) : contenu payant. On ne stocke que titre, extrait et lien, donc on peut le garder, mais ça mérite une décision écrite.
- **Doublon entre titres d'un même groupe** : garder une seule ligne et compter les reprises, ou rejeter les autres ? Le rapport doit dire combien de reprises on écarte.
- **Un même événement couvert par des journaux différents** (par exemple la convention des jeunes du RN, ou « 14 sportifs français arrêtés au Chili », Jaccard 0,86) : c'est du regroupement par thème, qui relève du TD 5, pas du nettoyage.

## À faire ensuite

- Étape 3 : numéroter les règles, donner pour chacune ce qu'elle écarte, pourquoi et un exemple, et vérifier avec le script qu'elles ne sont pas trop gourmandes.
- Après trois matins de rapports, ajuster au moins une règle et noter ici ce qui a changé et pourquoi.
