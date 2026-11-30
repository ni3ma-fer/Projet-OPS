# Qualité des données : pollueurs et règles d'exclusion

> Brouillon du TD 4, étape 1. Les règles (R01, R02…) seront ajoutées à l'étape 3.
> Source des constats : `scripts/explorer_brut.py` sur le brut du 30/11/2026 (premier passage de 9 h 31 : 650 items, 23 sources ; 686 items à 10 h).

## Constats sur le brut du 30/11

| Fait                                                                   | Valeur                                                                                                                    |
| ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| Items bruts / sources                                                  | 650 / 23 (Sud Ouest en échec : 403)                                                                                      |
| Rubrique vide                                                          | 192 (29 %), sur 7 sources : Nice-Matin, Libération, La Croix, HuffPost, Le Monde, Ouest-France, Slate                    |
| Dates dans le futur, titres vides, titres < 15 caractères             | 0                                                                                                                         |
| Encodage cassé (`Ã©`), HTML dans titre ou résumé, résumé vide | 0                                                                                                                         |
| Doublons exacts de titre entre sources                                 | 22 titres (24 après normalisation de la casse et de la ponctuation), jusqu'à ×6                                        |
| Doublons approximatifs (Jaccard ≥ 0,8 sur les mots)                   | 6 paires, dont 5 ne diffèrent que par la casse ou l'apostrophe : une seule vraie paire approximative (« Chili », 0,86) |

Conséquence : sur ces données, les règles « date future », « titre vide » et « encodage cassé » ne
rejettent rien aujourd'hui. On les garde comme garde-fous et comme contrôles de qualité (étape 6).
Sans rubrique pour 7 sources, un filtre par rubrique ne peut pas s'appliquer à tout : il faut aussi
des règles sur le titre et sur le lien.

## Articles collectés par source (30/11, 10 h)

686 items bruts, 23 sources qui ont répondu sur 24.

| Source                        | Items |
| ----------------------------- | ----- |
| La Dépêche du Midi          | 91    |
| Midi Libre                    | 71    |
| L'Indépendant                | 53    |
| Nice-Matin                    | 53    |
| Libération                   | 51    |
| La Croix                      | 43    |
| Le Figaro                     | 23    |
| L'Est Républicain            | 22    |
| Le Journal de Saône-et-Loire | 22    |
| 20 Minutes                    | 21    |
| HuffPost France               | 21    |
| Le Bien Public                | 21    |
| Le Dauphiné Libéré         | 21    |
| Le Républicain Lorrain       | 21    |
| Dernières Nouvelles d'Alsace | 20    |
| L'Humanité                   | 20    |
| La Tribune                    | 20    |
| Le Monde                      | 20    |
| Le Progrès                   | 20    |
| L'Alsace                      | 17    |
| L'Opinion                     | 15    |
| Ouest-France                  | 13    |
| Slate.fr                      | 7     |

**Sources qui ont dormi ou échoué :** Sud Ouest (403 Imperva, protection anti-robots, aucun contournement). Elle est remise à zéro à 9 h 43 pour la démonstration : 1 échec à 10 h, sommeil attendu à 11 h.

## Dix pollueurs repérés

Les lignes ci-dessous sont des hypothèses tirées de 24 h de données (un seul jour, 686 items) : à revérifier après trois matins de rapports. Les pollueurs 1 et 2 sont du même type (quiz), et l'article du Figaro avec Iris Mittenaere sert à la fois d'exemple de programme TV (n° 3) et de rubrique People : on compte donc environ huit types distincts.

| #  | Source                                            | Exemple (titre ou lien)                                                                                                                                    | Type                      | Pourquoi ça pollue                                                                | Règle envisagée                                                             |
| -- | ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- | ---------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| 1  | L'Est Républicain, Le Progrès, Le Bien Public… | « Quiz. Aurez-vous un sans-faute à ce questionnaire de culture générale et d'orthographe ? » (×5 sources)                                            | Jeu                       | Pas une information, rubrique Magazine Lifestyle                                   | R03_jeux : titre commençant par `Quiz`                                     |
| 2  | Le Républicain Lorrain                           | « Quiz. Êtes-vous incollable sur l'actualité en Lorraine en novembre ? »                                                                               | Jeu                       | Idem                                                                               | R03_jeux                                                                      |
| 3  | Le Figaro                                         | `tvmag.lefigaro.fr/programme-tv/people/…` (Iris Mittenaere et Antoine Dupont)                                                                           | Programme TV / people     | Lien du site TV Mag, pas de l'actualité du jour                                   | R02_tv : domaine `tvmag.` ou chemin `/programme-tv/`                      |
| 4  | L'Indépendant                                    | « PODCAST - Nos premières impressions sur GTA VI »                                                                                                      | Podcast                   | Contenu audio : résumé d'environ 220 caractères, mais non textuel               | R04_format : préfixe `PODCAST`                                             |
| 5  | La Dépêche du Midi, L'Indépendant              | « VIDEO. France-Afrique du Sud : "Quelqu'un peut m'expliquer ?"… » (×4)                                                                                | Vidéo                    | Contenu vidéo : résumé d'environ 210 caractères, mais l'article est une vidéo | R04_format : préfixe `VIDÉO`/`VIDEO` (à décider : écarter ou garder) |
| 6  | L'Est Républicain                                | « Photos. Haut-Doubs : le barrage du Châtelot déborde… »                                                                                              | Galerie photos            | Contenu non textuel                                                                | R04_format : préfixe `Photos`                                              |
| 7  | Est Républicain, Progrès, Dauphiné…           | « Insolite. La tarte de la dépression tu m'étonnes… » (×6 sources, 13 items Insolite)                                                                | Insolite / buzz           | Faible valeur pour une gazette de thèmes                                          | R05_rubrique : rubrique `Insolite` (à décider)                            |
| 8  | Midi Libre, La Dépêche du Midi                  | « Axelle Red chute en plein concert… », « Vianney prend parti… »                                                                                     | People                    | Hors périmètre d'actualité                                                      | R05_rubrique : rubrique `People`                                            |
| 9  | L'Opinion                                         | « Cognac, whisky... Notre sélection de spiritueux pour les fêtes » (rubrique `'O2 week-end`)                                                         | Guide d'achat / lifestyle | Proche du contenu commercial                                                       | R06_lifestyle : rubrique `O2 week-end` (à vérifier)                       |
| 10 | Plusieurs titres d'un même groupe                | « Justice. Procès de Nicolas Sarkozy : le début de la fin… » (×6 titres), « Datacenters… » (×5), « Heures creuses… » (×5, casse différente) | Doublon                   | Le même contenu compte six fois dans un thème                                    | R10_doublon_exact, R11_doublon_approx                                         |

À discuter en équipe :

- **La Tribune « Premium »** (Air & Cosmos Premium, La Tribune Dimanche Premium) : contenu payant. On ne stocke que titre, extrait et lien, donc on peut le garder, mais ça mérite une décision écrite.
- **Doublon entre titres d'un même groupe** : garder une seule ligne et compter les reprises, ou rejeter les autres ? Le rapport doit dire combien de reprises on écarte.
- **Un même événement couvert par des journaux différents** (par exemple la convention des jeunes du RN, ou « 14 sportifs français arrêtés au Chili », Jaccard 0,86) : c'est du regroupement par thème, qui relève du TD 5, pas du nettoyage.

## Règles formalisées (R00 à R11)


| Code          | Nom                      | Critère exact (sur données normalisées)                                                                    | Justification                                                                     | Exemple d'item écarté                                                      |
| ------------- | ------------------------ | ------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| **R00** | `integrite_minimale`   | Titre vide ou `< 15` caractères, URL invalide, date manquante ou dans le futur (`> run + 15 min`)        | Garde-fou technique : item inexploitable ou horodatage aberrant                   | Item sans lien ou daté dans le futur                                        |
| **R01** | `hors_fenetre_24h`     | `publie_le < (heure_run - 24h)`                                                                             | La Gazette ne couvre que l'actualité des dernières 24 heures                    | Article collecté la veille ayant dépassé la fenêtre glissante            |
| **R02** | `programme_tv`         | Domaine contenant `tvmag.` ou chemin URL contenant `/programme-tv/`                                       | Programme télévisuel hors périmètre d'information générale                  | `tvmag.lefigaro.fr/programme-tv/people/…`                                 |
| **R03** | `jeux_quiz`            | Titre commençant par `Quiz` (insensible à la casse, suivi de `.`, `:` ou espace)                      | Contenu ludique / magazine lifestyle, pas une actualité                          | « Quiz. Aurez-vous un sans-faute à ce questionnaire… »                   |
| **R04** | `format_non_textuel`   | Titre commençant par `PODCAST`, `VIDEO`, `VIDÉO` ou `Photos` (suivi de `.`, `:` ou `-`)       | Contenu audio/vidéo/galerie avec résumé trop pauvre pour le NLP                | « PODCAST - Nos premières impressions sur GTA VI »                        |
| **R05** | `rubrique_exclue`      | Rubrique (normalisée en minuscules) dans `{'insolite', 'people', 'programme tv', 'horoscope', 'jeux'}`     | Rubriques de divertissement/buzz polluant le regroupement thématique             | « Insolite. La tarte de la dépression… » (rubrique `Insolite`)         |
| **R06** | `lifestyle_commercial` | Rubrique dans `{'o2 week-end', "'o2 week-end'", "guide d'achat", 'shopping', 'bons plans'}`                 | Contenu promotionnel ou guide d'achat                                             | « Cognac, whisky... Notre sélection de spiritueux… » (`'O2 week-end'`) |
| **R10** | `doublon_exact`        | Même URL canonique ou même titre après normalisation (casse, accents, ponctuation, préfixe) déjà retenu | Évite la surreprésentation des dépêches mutualisées (ex. groupe EBRA ×6)    | « Justice. Procès de Nicolas Sarkozy… » (2e à 6e occurrence)            |
| **R11** | `doublon_approx`       | Similarité de Jaccard $\ge 0,85$ sur les tokens du titre normalisé avec un article déjà retenu          | Capture les reprises quasi identiques ne variant que d'un mot ou d'une apostrophe | Reprise EBRA avec variante de ponctuation/mot de liaison                     |

### Décisions éditoriales

* **Articles « Premium » (ex. *La Tribune Dimanche Premium*) :** conservés, car le titre et le chapô publics dans le flux RSS portent l'information thématique nécessaire au clustering (TD 5).
* **Doublons syndiqués (groupe EBRA) :** la première publication chronologique est conservée et le compteur `nb_reprises` est incrémenté à chaque reprise écartée (`R10` / `R11`).
* **Événement commun couvert par des rédactions distinctes :** conservé (relève du regroupement thématique BERTopic au TD 5).

## Premier rapport de contrôle (30/11/2026 à 09 h 45 UTC)

| Indicateur               | Valeur                                                                             |
| ------------------------ | ---------------------------------------------------------------------------------- |
| Articles bruts lus       | 664                                                                                |
| Articles propres retenus | 578 (87,0 %)                                                                       |
| Articles rejetés        | 86 (13,0 %)                                                                        |
| Détail des rejets       | `R10_doublon_exact` : 47 · `R01_hors_fenetre_24h` : 12 · `R05_rubrique_exclu |
