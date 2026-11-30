# Qualité des données : pollueurs et règles d'exclusion

> TD 4 : étape 1 (constats, pollueurs), puis étapes 2 à 5 (normalisation, règles, contrôles, rapport).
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

## Normalisation (étape 2)

Une fonction pure par transformation (`src/gazette/normalisation.py`), un test par fonction
(`tests/test_normalisation.py`). Appliquées dans cet ordre à `titre`, `resume` et `rubrique` :

| Fonction | Ce qu'elle fait | Exemple |
|---|---|---|
| `retirer_html` | balises remplacées par un espace | `<p>Le <b>Sénat</b></p>` → `Le Sénat` |
| `decoder_entites` | entités HTML décodées | `&laquo;&nbsp;oui&nbsp;&raquo;` → `« oui »` |
| `reparer_encodage` | UTF-8 relu en CP1252 réparé, séquence par séquence (un texte sain n'est pas touché) | `Ã‰lections` → `Élections` |
| `normaliser_espaces` | espaces insécables (320 titres le 30/11), tabulations, retours → un espace | `Prix : 10` |
| `borner` | extrait coupé à 300 caractères sur une fin de mot, terminé par `…` | |
| `date_utc` | date ISO 8601 convertie en UTC ; sans fuseau = UTC ; illisible = `None` | `10:00+01:00` → `09:00+00:00` |
| `cle_titre` | clé de dédoublonnage : sans surtitre (`Justice. `), sans accents ni ponctuation, minuscules | `Justice. L'OM gagne !` → `l om gagne` |

## Règles d'exclusion (étape 3)

Code : `src/gazette/regles.py` (regex, listes et seuils en tête de fichier). Tests : `tests/test_regles.py`
sur la fixture `tests/fixtures/brut_pollue.jsonl`. Un article rejeté porte **une seule règle** : la
première qui répond, dans l'ordre du tableau (champs inutilisables d'abord, puis contenu, puis doublons).
La numérotation envisagée à l'étape 1 (R10/R11 pour les doublons) devient R09/R10.

| Ordre | Règle | Ce qu'elle écarte | Pourquoi | Exemple (brut du 30/11) |
|---|---|---|---|---|
| 1 | `R06_titre_vide` | titre vide après nettoyage, ou gabarit du CMS jamais rempli (`$content.`, `{{`, `${`) | rien à afficher, rien à regrouper | Le Républicain Lorrain, « Vidéo. $content.TitleNoTags » |
| 2 | `R07_date_future` | date > maintenant + 5 min, ou date absente / illisible | fausse la fraîcheur de l'édition | garde-fou (0 le 30/11) |
| 3 | `R08_encodage` | encodage encore cassé après réparation (`Ã©`, `�`) | titre illisible dans l'édition | garde-fou (0 le 30/11) |
| 4 | `R01_publi` | publi-reportage, contenu sponsorisé ou partenaire, bons plans, « notre sélection », code promo (titre, lien ou rubrique) | contenu commercial, pas de l'information | L'Opinion, « Cognac, whisky... Notre sélection de spiritueux » |
| 5 | `R02_horoscope_tv` | horoscope, programme télé, `tvmag.`, `/programme-tv/` | hors actualité | Le Figaro, `tvmag.lefigaro.fr/programme-tv/actu-tele/…` |
| 6 | `R03_jeux` | titre **commençant** par Quiz, Jeu-concours, Mots croisés, Sudoku… ou lien `/quiz/`, `/jeux-concours/` | un jeu n'est pas une info ; le mot seul ne suffit pas (« remporte le concours Maestro Chef » est gardé) | Le Progrès, « Quiz. Aurez-vous un sans-faute… » |
| 7 | `R04_format` | titre commençant par PODCAST, Photos, Diaporama, En images | contenu non textuel : l'extrait ne dit rien du sujet. **VIDÉO est gardé** (l'article porte un vrai sujet) | L'Indépendant, « PODCAST - Nos premières impressions sur GTA VI » |
| 8 | `R05_rubrique` | rubriques People, Insolite, Horoscope, Jeux, 'O2 week-end, Actu télé ; surtitre `Insolite.` / `People.` | hors périmètre d'une gazette d'actualité. **Magazine Lifestyle n'est pas exclue** : elle contient « Heures creuses, prix du gaz, hausse du Smic » | Midi Libre, « Axelle Red chute en plein concert » (People) |
| 9 | `R09_doublon_exact` | même `cle_titre` qu'un article déjà gardé (ce passage ou les 48 h précédentes) | une reprise ne doit pas compter six fois dans un thème | « Justice. Procès de Nicolas Sarkozy : le début de la fin » ×6 (EBRA) |
| 10 | `R10_doublon_approx` | Jaccard sur les mots des clés ≥ 0,8 (titres d'au moins 4 mots) **et** extraits proches (Jaccard ≥ 0,6 ; sans extrait comparable, le titre seul décide) | dépêche reprise « à deux mots près » | HuffPost « Au Chili, 14 sportifs français arrêtés… » ≈ Libération (0,86) |

**Quel doublon est gardé ?** Les articles sont traités du plus ancien au plus récent : l'original est
gardé, les reprises sont rejetées avec, dans `rejets.detail`, la source de l'article gardé.

**Essai sur le brut du 30/11 (649 items) :** 578 gardés, 71 rejetés (11 %) : R09 ×42, R05 ×15, R03 ×5,
R04 ×5, R02 ×2, R01 ×1, R10 ×1. Aucun faux positif sur les cas pièges (Magazine Lifestyle, concours
Maestro Chef, vidéos HuffPost).

**À surveiller dans les rapports :** `R05_rubrique` écarte aussi des reportages locaux classés
« Insolite » par EBRA (« Hautes-Alpes. Trois mois sans voir le soleil dans ce hameau ») : candidate
naturelle au premier ajustement.

## Contrôles de qualité (étape 4)

Tâche `controler` du DAG `collecte_sources`, après `nettoyer`, à chaque passage (toutes les 30 min).
Ce ne sont pas des tests : ils vérifient des **faits sur les vraies données**.

| Fait | Mesure | Seuil |
|---|---|---|
| `aucune_date_future` | articles propres datés après maintenant + 5 min | 0 |
| `aucun_titre_vide` | articles propres au titre vide | 0 |
| `taux_rejet_par_source` | rejetés / entrés du jour, pour chaque source d'au moins 5 items | ≤ 0,8 (`QUALITE_SEUIL_REJET`) |
| `poids_regle_par_source` | part d'une source (au moins 10 entrées) retirée par une règle de contenu ; les doublons R09 et R10 sont exclus, car entre titres d'un même groupe c'est attendu | ≤ 0,3 (`QUALITE_SEUIL_REGLE`) |
| `articles_propres_alimentee` | articles propres ajoutés depuis 24 h | ≥ 1 |

- **Outil : assertions maison.** Quelques requêtes SQL et des seuils ne justifient pas d'ajouter Great
  Expectations ou Soda (dépendances lourdes) à l'image Airflow. À réévaluer si les contrôles se multiplient.
- **Résultats :** table `controles` (historique par passage), métriques au format Prometheus dans
  `data/metriques/qualite.prom` (collectées au TD 8), ligne JSON `controles_qualite` dans les journaux.
- **Alerte : par mail.** Si un fait est faux, un mail part à toute l'équipe et la tâche passe en rouge dans Airflow.
  - Configuration dans `.env` : `ALERTE_SMTP_HOST`, `ALERTE_SMTP_PORT`, `ALERTE_SMTP_USER`, `ALERTE_SMTP_PASSWORD`, `ALERTE_MAIL_TO` (plusieurs adresses séparées par des virgules).
  - Avec Gmail, utiliser un mot de passe d'application. Il reste dans `.env`, jamais dans git.
  - Un webhook Discord ou Slack (`ALERTE_WEBHOOK_URL`) peut s'ajouter en second canal.
  - Anti-spam : la même alerte part au plus une fois toutes les 6 h ; un nouveau fait faux part tout de suite.
  - Pourquoi le mail : tout le monde le lit, sans outil de plus à installer.
- **Déclencher l'alerte pour de vrai :** `QUALITE_SEUIL_REJET=0.01` dans `.env` puis
  `docker compose up -d airflow` (un vrai fait devient faux), ou
  `docker exec gazette-airflow python -m gazette.controles --test-alerte`.

**Quand `poids_regle_par_source` est en échec :** le mail nomme la règle et la source (« R05_rubrique 35 % de Le Dauphiné Libéré (7/20) »). On lit d'abord les exemples de la section « Règles à regarder » du rapport, **avant** de toucher au code : un fort pourcentage est un signal, pas un verdict. Si ce sont de vrais articles écartés à tort, on corrige la règle et on note l'ajustement dans le journal ; sinon on note pourquoi c'est normal.

## Rapport de qualité (étape 5)

`data/rapports/qualite-AAAA-MM-JJ.md` (`RAPPORTS_DIR`), réécrit à chaque passage et cumulé sur la
journée (UTC). Le bilan de chaque passage est aussi archivé en JSON dans `passages_qualite.bilan`.
Le rapport donne :

- entrés, gardés, rejetés et le taux de rejet ;
- les rejets **par règle** (y compris les règles à 0) ;
- les rejets **par source**, triés par taux de rejet décroissant, avec les règles qui ont joué ;
- les **cinq rejets les plus fréquents** (règle, source, nombre, exemple, pourquoi) ;
- l'état des contrôles du dernier passage.

Une règle trop gourmande se voit à deux endroits : sa part dans « par règle », et une source en tête
du tableau « par source ».

## Évaluation des règles : poids et précision

But : savoir, **avant de modifier une règle**, combien elle pèse et si elle a raison. Code :
`src/gazette/evaluation.py`. Rapport : `data/rapports/regles-AAAA-MM-JJ.md`.

```bash
python -m gazette.evaluation echantillon   # ajoute des articles à juger dans evaluation/annotations.csv
#   -> remplir la colonne `pollution` : oui / non (et un commentaire si besoin)
python -m gazette.evaluation rapport       # poids + précision + diagnostic par règle
```

**Le poids** se mesure sans annotation, sur tout le brut disponible (48 h) :

| Mesure | Ce qu'elle dit |
|---|---|
| `seule` | articles que la règle écarterait si elle était seule. C'est sa portée réelle, indépendante de l'ordre. |
| `effective` | articles qu'elle écarte vraiment (première règle qui répond). C'est ce que compte le rapport de qualité. |
| `exclusive` | articles qu'aucune autre règle de contenu n'écarte. C'est **ce qu'on perd si on la supprime**. |
| part par source | une règle qui retire plus de 30 % d'une source (au moins 10 entrées) est signalée « pèse lourd ». |
| chevauchements | deux règles sur le même article : l'ordre décide laquelle est comptée. |

**La précision** demande un jugement humain sur un échantillon :

- **Échantillon stratifié.** On tire jusqu'à 15 rejets par règle et 40 articles gardés, au hasard avec une graine fixe (donc reproductible), sans reprendre un article déjà jugé.
- **On juge l'article, pas la décision.** La question est « est-ce de la pollution pour une gazette d'actualité ? ». Une règle modifiée est donc réévaluée sur les mêmes annotations, sans tout rejuger.
- **Précision d'une règle** : la part des articles qu'elle écarte que l'humain juge « oui ». Elle est donnée avec un intervalle de Wilson à 95 % : sur 10 annotations parfaites, on ne peut pas affirmer mieux que 72 %.
- **Fuite** : un article gardé jugé « oui » est une pollution qu'aucune règle n'attrape. C'est une piste pour une nouvelle règle. La **couverture** est la part des pollutions jugées qui sont bien écartées.

**Diagnostic automatique** (seuils en tête de `evaluation.py`) :

| Diagnostic | Ce qu'il signale |
|---|---|
| `TROP BLOQUANTE` | précision < 90 % sur au moins 10 annotations |
| `pèse lourd sur …` | la règle retire plus de 30 % d'une source |
| `précision inconnue` | moins de 10 annotations : il faut annoter avant de conclure |
| `inactive` | ne se déclenche pas sur le corpus : garde-fou (R07, R08) ou règle morte |
| `redondante` | ne se déclenche que sur des articles déjà écartés par une règle placée avant |

**Modifier une règle, la bonne boucle :**
1. Lancer le rapport et repérer la règle `TROP BLOQUANTE` ou qui `pèse lourd`.
2. Lire ses faux positifs (section du rapport).
3. Modifier la règle et ajouter un test sur un faux positif.
4. Relancer le rapport : la précision et le poids se recalculent sur les mêmes annotations.
5. Noter le changement et son effet mesuré dans le journal des ajustements.

**Premier rapport (30/11, 785 articles, avant annotation)** :
- `R09` pèse plus de 30 % sur cinq titres EBRA (DNA, L'Alsace, Le Progrès, Le Bien Public, L'Est Républicain). C'est attendu : le groupe partage ses articles.
- `R10` est passé de 1 à 13 rejets. Il s'agit surtout de la même information couverte par plusieurs journaux : la condamnation de Rima Hassan apparaît dans Ouest-France, Le Monde, La Croix, L'Humanité, HuffPost et 7 titres EBRA.
  - Ce sont des reprises de dépêche (R10 a raison) ou des articles distincts (R10 efface un signal utile au TD 5) ?
  - **C'est l'annotation qui tranchera.**
- `R06` attrape le gabarit `$content.TitleNoTags` dans 6 titres EBRA, et pas seulement un.

`evaluation/annotations.csv` est versionné : c'est un travail d'équipe. Il ne contient que des titres et des liens, ce qu'on a le droit de garder. Il est séparé par des `;` et encodé en UTF-8 avec BOM, pour s'ouvrir dans Excel comme dans VS Code.

## Journal des ajustements

À remplir après chaque lecture du rapport : date, règle, ce qui a changé, pourquoi, effet mesuré.

| Date | Règle | Changement | Pourquoi | Effet |
|---|---|---|---|---|
| 30/11 | `R03_jeux` | le mot « concours » seul ne suffit plus, il faut un préfixe de titre | « remporte le concours Maestro Chef » est une information | 1 faux positif évité |
| 30/11 | `R05_rubrique` | « Magazine Lifestyle » retirée des rubriques exclues | elle contient de l'actualité pratique | « Heures creuses, prix du gaz… » gardé |
| 30/11 | `R06_titre_vide` | écarte aussi un titre resté en gabarit du CMS (`$content.`, `{{`, `${`) ; le contrôle `aucun_titre_vide` le compte aussi | lu dans les données du passage de 11 h 38 : « Vidéo. $content.TitleNoTags » (Le Républicain Lorrain) était entré dans `articles_propres` | l'item est rejeté ; celui déjà stocké fait échouer le contrôle, ce qui déclenche la première vraie alerte |
| 30/11 | `R10_doublon_approx` | compare aussi l'extrait : deux titres proches ne suffisent plus, l'extrait doit avoir un Jaccard ≥ 0,6 (`SEUIL_EXTRAIT`) | sur 13 rejets R10 examinés dans le brut du 30/11, 4 étaient des articles distincts (extraits différents) : précision de 9 sur 13, soit 69 %. La condamnation de Rima Hassan est écrite par plusieurs rédactions (Ouest-France, L'Humanité, La Croix, HuffPost) dont les titres se ressemblent mais pas les extraits | sur 33 paires de titres proches, l'extrait vaut ≤ 0,35 (rédactions distinctes) ou 1,0 (même article repris), rien entre les deux. R10 passe de 14 à 2 rejets sur le brut ; les 4 faux positifs annotés sont gardés ; les 5 reprises EBRA sont désormais écartées par R09 |
| 30/11 | `R09_doublon_exact` | compare aussi l'extrait : même titre ne suffit plus, l'extrait doit avoir un Jaccard ≥ 0,6 avec un original gardé (sans extrait comparable, le titre seul décide) | mesure sur 112 rejets R09 : 110 sont de vrais doublons (extraits ≥ 0,9), 2 sont des articles distincts sous un même titre (« Rima Hassan condamnée… », La Dépêche du Midi et Le Figaro contre Le Monde, extraits à 0,12 et 0,23) | précision R09 de 98 % à 100 % sur le brut du jour ; R09 passe de 112 à 110 rejets |

## À faire ensuite

- Lire le rapport trois matins de suite et ajuster au moins une règle (journal ci-dessus).
- Trancher en équipe : La Tribune « Premium », `R05` sur Insolite, garder ou non les `VIDÉO`.

## Pistes d'amélioration

Idées relevées en comparant avec la branche `feat/td4-qualite` :

- **Règle de fenêtre de 24 h** : le collecteur écarte déjà les articles de plus de 24 h à la collecte,
  et la fenêtre de 24 h de l'édition sera appliquée au moment de la publier. Le TD 4 ne la demande pas
  comme règle de nettoyage.
- **`nb_reprises`** : *retenu et codé* (migration `003_reprises.sql`). Chaque reprise écartée par
  `R09` ou `R10` incrémente `articles_propres.nb_reprises` de l'article gardé ; le rapport liste les
  cinq articles les plus repris. Sert au poids d'un thème au TD 5.
- **URL canonique** (non retenue) : retirer les paramètres de suivi avant de calculer l'identifiant.
  Elle changerait aussi `id = sha256(slug + lien)`, calculé par le collecteur, donc la traçabilité. Mesure du
  30/11 : 43 liens sur 787 portent des paramètres (`utm_*`, `at_medium`, `at_campaign`), tous chez
  20 Minutes (22) et Ouest-France (21), et aucun article n'est écrit deux fois à cause d'eux. À
  ajouter seulement si un faux doublon apparaît dans les rapports.
