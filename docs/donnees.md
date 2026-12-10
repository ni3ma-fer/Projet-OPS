
# Dictionnaire des données (TD 3, complété au TD 4)

Trois endroits portent des données : le **brut** (articles collectés), la table **`sources`** (catalogue et état de chaque journal) et les **journaux** (une ligne JSON par source et par passage).

## 1. Brut : `articles_bruts`

Fichiers JSON Lines : `data/raw/articles_bruts/dt=AAAA-MM-JJ/<slug>.jsonl`. Une ligne par article, un fichier par source et par jour (le dossier `dt=` est la date de récupération, en UTC).

| Champ           | Type                  | Exemple                                         | Description                                                                                                                           |
| --------------- | --------------------- | ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `id`          | texte (16 car.)       | `cb3b66def4f73543`                            | Empreinte SHA-256 (tronquée) de `slug de la source` + `lien`. Stable : le même article d'une source a toujours le même `id`. |
| `source`      | texte                 | `Libération`                                 | Nom du journal, identique à la colonne `nom` de la table `sources`.                                                              |
| `lien`        | texte (URL)           | `https://www.liberation.fr/politique/…`      | Adresse de l'article chez l'éditeur. Avec `source`, c'est la clé de dédoublonnage.                                               |
| `titre`       | texte                 | `«En dix ans» : quand le Modem…`           | Titre du flux, entités HTML décodées. Jamais vide : un article sans titre est ignoré.                                             |
| `resume`      | texte                 | `Le site internet lancé par les députés…` | Extrait du flux, sans HTML, 300 caractères au plus (terminé par `…` si tronqué). Peut être vide.                               |
| `publie_le`   | texte (ISO 8601, UTC) | `2026-11-24T18:27:03+00:00`                   | Date de publication annoncée par le flux. Toujours renseignée dans le brut : un article sans date est écarté.                     |
| `recupere_le` | texte (ISO 8601, UTC) | `2026-11-24T18:38:44.274521+00:00`            | Moment où la collecte a écrit la ligne.                                                                                             |
| `rubrique`    | texte ou `null`     | `Politique`                                   | Première catégorie annoncée par le flux. `null` si le flux n'en donne pas (cas de Libération).                                  |
| `payload`     | objet                 | voir ci-dessous                                 | Métadonnées brutes du flux, **sans texte ni auteur**.                                                                         |

Contenu de `payload` :

| Clé            | Description                                                                          |
| --------------- | ------------------------------------------------------------------------------------ |
| `guid`        | Identifiant donné par l'éditeur dans le flux (souvent égal au lien), ou `null`. |
| `tags`        | Liste de toutes les catégories du flux (peut être vide).                           |
| `publie_brut` | Date de publication telle qu'écrite dans le flux, avant conversion en UTC.          |

### Règles du brut

- **Moins de 24 h** : seuls les articles publiés depuis moins de 24 h sont gardés.
- **Sans doublon** : un article déjà stocké pour la même source (même `lien`) n'est pas réécrit. Deux passages de suite ne créent aucune ligne en double.
- **Purge sous 48 h** : les dossiers `dt=` plus vieux que 48 h sont supprimés à chaque passage.
- **Pas de donnée personnelle, pas d'article entier** (cadrage) : on garde le titre, un extrait, le lien et la date. Le nom de l'auteur n'est pas conservé.

## 2. Table `sources` (PostgreSQL)

Créée par la migration `src/gazette/migrations/001_sources.sql`. L'identité de chaque source vient de `sources.csv` (copiée à chaque passage, sans toucher à l'état) ; l'état est écrit par la collecte.

| Colonne                | Type          | Description                                                                             |
| ---------------------- | ------------- | --------------------------------------------------------------------------------------- |
| `slug`               | texte, clé   | Identifiant court (`le-monde`). Nom des fichiers du brut.                             |
| `nom`                | texte, unique | Nom du journal (`Le Monde`).                                                          |
| `type`               | texte         | `PQN` (presse nationale) ou `PQR` (presse régionale).                              |
| `url_flux`           | texte         | Adresse du flux RSS/Atom.                                                               |
| `actif`              | booléen      | `false` : la source n'est jamais collectée.                                          |
| `statut`             | texte         | `inconnu`, `ok`, `degrade`, `panne` ou `sommeil` (voir `docs/collecte.md`). |
| `derniere_tentative` | horodatage    | Dernier passage, réussi ou non.                                                        |
| `derniere_reussite`  | horodatage    | Dernier passage au statut `ok`.                                                       |
| `echecs_consecutifs` | entier        | Nombre de pannes de suite. Remis à 0 au premier passage qui n'est pas une panne.       |
| `code_http`          | entier        | Code HTTP de la dernière réponse (`null` si erreur réseau).                        |
| `erreur`             | texte         | Message de la dernière erreur (`null` si tout va bien).                              |
| `etag`               | texte         | En-tête `ETag` de la dernière réponse, renvoyé en `If-None-Match`.              |
| `last_modified`      | texte         | En-tête `Last-Modified`, renvoyé en `If-Modified-Since`.                          |

Le fichier `schema_migrations` (même base) garde la liste des migrations déjà appliquées.

## 3. Journaux

Une ligne JSON par événement, sur la sortie standard (visible dans les journaux des tâches Airflow). Tous les événements portent un `horodatage` (UTC).

`source_collectee` : une ligne par source et par passage.

| Champ          | Description                                                                        |
| -------------- | ---------------------------------------------------------------------------------- |
| `source`     | Slug de la source.                                                                 |
| `statut`     | `ok`, `degrade` ou `panne`.                                                  |
| `code_http`  | Code HTTP final (`null` si erreur réseau). `304` = rien de neuf.              |
| `tentatives` | Nombre d'essais effectués (1 à 3).                                               |
| `recus`      | Articles lus dans le flux.                                                         |
| `ecrits`     | Nouveaux articles ajoutés au brut.                                                |
| `ignores`    | `recus` − `ecrits` : articles de plus de 24 h, sans date, ou déjà stockés. |
| `duree_s`    | Durée de la collecte de cette source, en secondes.                                |
| `erreur`     | Message d'erreur, ou `null`.                                                     |

`passage_termine` : une ligne par passage, avec les compteurs : `sources` (nombre collectées), `par_statut`, `recus`, `ecrits`, `ignores`, `dossiers_purges`. Une source en `sommeil` n'est pas collectée : elle n'est pas comptée dans `sources`.

## 4. Fichiers d'état (secondaires)

`data/etat/<slug>.json` et `data/etat/etat_sources.csv` : copie de l'état de chaque source, écrite à chaque passage. La table `sources` fait référence ; ces fichiers sont conservés pour un rapport lisible sans base.

## 5. Données nettoyées (TD 4, PostgreSQL)

Créées par la migration `src/gazette/migrations/002_qualite.sql` (la colonne `nb_reprises` par
`003_reprises.sql`), alimentées à chaque passage par la
tâche `nettoyer` du DAG `collecte_sources`. Règles et contrôles : `docs/qualite.md`.

### `articles_propres` : ce que l'édition a le droit d'utiliser

| Colonne | Type | Description |
|---|---|---|
| `id` | texte, clé | **Identifiant de la ligne du brut** (`sha256(slug + lien)`, 16 car.) : lien de traçabilité. |
| `source` | texte | Nom du journal (= `sources.nom`). |
| `lien` | texte | Adresse de l'article chez l'éditeur (lien retour obligatoire dans l'édition). |
| `titre` | texte, non vide | Titre normalisé (HTML, entités, encodage, espaces). |
| `extrait` | texte, ≤ 300 car. | Résumé normalisé et borné. |
| `rubrique` | texte ou `null` | Rubrique normalisée. |
| `publie_le` | horodatage UTC | Date de publication. |
| `recupere_le` | horodatage UTC | Moment de la collecte (copié du brut). |
| `cle_titre` | texte | Titre réduit pour le dédoublonnage (sans surtitre, accents, ponctuation). |
| `fichier_brut` | texte | Fichier JSON Lines d'origine (`dt=2026-11-30/le-monde.jsonl`). |
| `passage_id` | entier | Passage de qualité qui l'a gardé (`passages_qualite.id`). |
| `nettoye_le` | horodatage | Moment de l'insertion. |
| `nb_reprises` | entier, ≥ 0 | Reprises du même titre par d'autres journaux, écartées par `R09` / `R10` (0 = jamais repris). Sert au poids d'un thème au TD 5. |

### `rejets` : ce qui a été écarté, et pourquoi

Mêmes `id`, `source`, `lien`, `titre`, `publie_le`, `fichier_brut`, `passage_id`, plus :
`regle` (identifiant, `R01_publi`…), `detail` (pourquoi, lisible : « même titre que L'Alsace »,
« Jaccard 0.86 avec un titre de Libération »), `rejete_le`.

### `passages_qualite` et `controles`

`passages_qualite` : une ligne par passage (`debut`, `fin`, `entres`, `gardes`, `rejetes`, `bilan`
JSON avec les rejets par règle et les purges). `controles` : une ligne par fait vérifié et par
passage (`nom`, `ok`, `valeur`, `seuil`, `detail`).

## 6. Contrat de données

**Fraîcheur.**
- La collecte passe toutes les 30 min, puis `nettoyer` et `controler` dans le même run.
- Un article est dans `articles_propres` au plus ~30 min après sa parution dans le flux.
- Le brut ne garde que les articles de moins de 24 h. Le contrôle `articles_propres_alimentee` alerte si rien n'est entré depuis 24 h.

**Rétention** (appliquée à chaque passage, sauf mention contraire) :

| Donnée | Durée | Où ça va ensuite |
|---|---|---|
| Brut JSON Lines | 48 h | supprimé (`purger_anciens`) |
| `articles_propres` | 90 jours après `publie_le` | supprimé (`purger_retention`) |
| `rejets` | 30 jours | supprimé : sert à régler les règles, pas d'archive |
| Rapports de qualité | 90 jours | à purger avec les éditions (TD 7) |
| Éditions HTML | 30 jours en ligne | au-delà, déplacées vers un stockage froid (à mettre en place avec la publication) |

**Pourquoi 48 h de brut, et pas 90 jours comme l'exemple de l'énoncé :** les CGU de La Tribune limitent la conservation des contenus téléchargés à 48 h (la clause la plus stricte de nos sources, voir `docs/cadrage.md`), et le brut ne sert qu'à rejouer le nettoyage d'une édition qui ne porte que sur les dernières 24 h, ce que 48 h couvrent avec un jour de marge en cas de panne, tandis que ce qui doit durer (titre, extrait, lien, date, source) est conservé 90 jours dans `articles_propres`.

**Ce qu'on ne stocke pas :**
- le texte intégral, les images et les commentaires ;
- le nom de l'auteur ;
- aucune donnée personnelle (pas de compte, pas de lecteur, pas d'adresse IP).

On ne garde que ce qu'on a le droit de republier : titre, extrait court (300 caractères), lien, date et source.

**Traçabilité.**
- **Article propre → brut :** l'`id` d'un article propre (ou rejeté) est celui de sa ligne dans le brut.
- **Brut → fichier :** `fichier_brut` donne le fichier JSON Lines d'origine, et `source` mène à la ligne de la table `sources` (URL du flux, état de la collecte).
- **Article → passage :** `passage_id` donne le passage de qualité, avec son bilan et ses contrôles.
- **Après les 48 h du brut :** l'`id` et le `lien` restent la preuve d'origine, car `id = sha256(slug + lien)` se recalcule.

## 7. L'édition (TD 7) : contrat de sortie

L'édition est une **page HTML statique**, un seul format en v1. Son contrat est sa structure : un consommateur (un script, un autre site) peut s'appuyer sur les balises, classes et attributs ci-dessous. Version du schéma : **1.0**, lisible dans la page (`<meta name="gazette-schema" content="1.0">`).

### Fichiers et URL stable

Dossier `EDITIONS_DIR` (par défaut `data/editions/`, volume monté dans les conteneurs) :

| Fichier | Contenu |
|---|---|
| `AAAA-MM-JJ.html` | L'édition archivée du jour. Jamais écrasée une fois publiée. |
| `index.html` | **L'URL stable** : toujours la dernière édition publiée. Si une édition est refusée, elle reste celle de la veille. |
| `brouillons/AAAA-MM-JJ.html` | L'édition générée avant contrôle (gardée même si elle est refusée, pour comprendre). |
| `controles/AAAA-MM-JJ.json` | Le rapport de livraison : statut, contrôles, valeurs, refus. Une fois l'édition publiée, il n'est plus remplacé. |
| `controles/historique.jsonl` | Une ligne par exécution, y compris les essais et les refus. |

Rétention : éditions 30 jours en ligne (voir §6) ; brouillons et rapports de contrôle 90 jours, à purger avec les rapports de qualité.

### Schéma 1.0 de la page

| Élément | Attributs / contenu | Règle |
|---|---|---|
| `<meta name="gazette-schema">` | `content="1.0"` | Version du schéma. |
| `<main class="edition">` | `data-date="AAAA-MM-JJ"`, `data-run-id` | Date de l'édition (heure de Paris) et run de regroupement qui a produit les thèmes. |
| `<section class="theme">` (1 par thème) | `data-rang="1..n"` | Classés du plus gros au plus petit. Au moins 10, 15 visés. |
| `<h2 class="theme-titre">` | texte | Titre d'un article réel du thème (pas de texte généré). |
| `<p class="theme-meta">` | « Thème n · N articles · mots-clés : … » | `N` = taille du thème dans le regroupement. |
| `<li class="article">` (3 à 5 par thème) | `<a href rel="noopener">titre</a>` + `<span class="source" data-type="PQN\|PQR">nom</span>` | Un article par source et par thème ; lien retour vers l'éditeur, sans paramètre de suivi. |
| `<footer class="couverture">` | 5 couples `<dt>/<dd>` | Articles (fenêtre en heures), Sources (PQN, PQR), Générée le (heure de Paris), Version du modèle, Run. |

Tout texte venant des flux est échappé. On n'affiche que le titre, la source, le lien et la date de génération : jamais d'extrait ni de texte d'article.

**Versionnement.** Ajouter un élément ou un attribut optionnel = version mineure (1.1). Renommer, retirer ou changer le sens d'un élément = version majeure (2.0), annoncée au journal de bord. Un consommateur lit `gazette-schema` et refuse une version majeure inconnue.

### Règles de contenu

- Thèmes : ceux du dernier run publié (`affiche` vrai, au plus 15), version du modèle en service tracée en pied.
- Articles : au plus un par source et par thème, les mieux classés (probabilité d'appartenance) puis les plus récents.
- Fraîcheur : seuls les articles publiés depuis moins de 24 h **au moment de la génération** sont retenus. Le regroupement date au plus de la demi-heure précédente et l'édition de 7 h peut lui être postérieure : sans ce filtre, un article en bord de fenêtre ferait échouer le contrôle `fraicheur`.
- Un thème qui n'atteint pas 3 articles est écarté et listé dans `themes_ecartes` du rapport, jamais publié vide.
- Un même titre n'est affiché qu'une fois, même si deux journaux le publient (affichage seulement : les deux articles restent en base).
- Un lien n'apparaît qu'une fois dans l'édition ; les paramètres de suivi (`utm_*`, `at_*`, `ns_*`, `fbclid`, `gclid`, `xtor`) sont retirés.

### Contrôles en sortie

Seuils dans `config/edition.yaml` (à valider en équipe). **Un contrôle en échec bloque la publication** : l'édition reste en brouillon, le rapport dit pourquoi, la commande sort en code 2 et la tâche du DAG est rouge.

| Contrôle | Vérifie | Seuil |
|---|---|---|
| `fraicheur` | aucun article affiché de plus de 24 h à la génération | 24 h |
| `themes_non_vides` | chaque thème a 3 à 5 articles | 3 à 5 |
| `liens_uniques` | aucun lien affiché deux fois | 0 doublon |
| `articles_suffisants` | articles dans la fenêtre de 24 h | ≥ 300 |
| `sources_suffisantes` | sources PQN + PQR dans la fenêtre | ≥ 12 |
| `themes_suffisants` | thèmes dans l'édition | ≥ 10 |
| `heure_limite` | génération terminée avant 7 h 30 (Paris), le jour de l'édition | 07:30 |
| `page_conforme` | la page respecte le schéma 1.0 (méta, date, run, sections, articles, pied) | 0 écart |

Exécution manuelle : `--hors-horaire` rend `heure_limite` non bloquant. Il reste mesuré, listé dans `ignores` du rapport, et n'existe jamais dans l'exécution planifiée.

### Rapport de livraison (`controles/AAAA-MM-JJ.json`)

`statut` (`publiee`, `verifiee`, `refusee`, `deja_publiee`), `date`, `run_id`, `version_modele`, `genere_le`, `termine_le`, `duree_s`, `nb_themes`, `nb_articles_affiches`, `themes_ecartes`, `refus` (noms des contrôles en échec), `ignores`, et `controles` (une entrée par contrôle : `nom`, `ok`, `valeur`, `seuil`, `detail`, `ignore`).

Une exécution tardive le même jour ne remplace pas l'édition de 7 h : statut `deja_publiee`.
