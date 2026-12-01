"""Regroupement thematique (BERTopic) et tracabilite des runs MLOps (TD 5)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from psycopg import Connection
from psycopg.types.json import Json

from gazette.embeddings import EncodeurFn, obtenir_embeddings, texte_article

if TYPE_CHECKING:
    import numpy as np

CHEMIN_CONFIG_DEFAUT = Path("config/clustering.yaml")


def charger_config(chemin: Path | str | None = None) -> dict[str, Any]:
    """Charge la configuration YAML du clustering.

    Si `vectorizer.stop_words_fichier` est renseigne, la liste de mots vides est lue dans ce
    fichier (un mot par ligne, `#` pour un commentaire), relatif au dossier du YAML, puis
    injectee dans `vectorizer.stop_words` : elle est ainsi tracee avec les parametres du run.
    """
    cible = Path(chemin or os.getenv("CLUSTERING_CONFIG") or CHEMIN_CONFIG_DEFAUT)
    with cible.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return completer_config(cfg, lambda nom: (cible.parent / nom).read_text(encoding="utf-8"))


def completer_config(cfg: dict[str, Any], lire: Any) -> dict[str, Any]:
    """Injecte dans la config le contenu des fichiers qu'elle reference (`lire(nom) -> texte`).

    * `vectorizer.stop_words_fichier` -> `vectorizer.stop_words` (un mot par ligne) ;
    * `grands_themes.fichier` -> `grands_themes.liste` (noms et phrases d'exemple).
    Le contenu fait ainsi partie des parametres : il est trace avec le run et versionne
    dans le registre (le modifier change l'empreinte de la version).
    """
    nom_fichier = (cfg.get("vectorizer") or {}).get("stop_words_fichier")
    if nom_fichier:
        lignes = lire(nom_fichier).splitlines()
        cfg["vectorizer"]["stop_words"] = [
            ligne.strip() for ligne in lignes if ligne.strip() and not ligne.startswith("#")
        ]
    fichier_gt = (cfg.get("grands_themes") or {}).get("fichier")
    if fichier_gt:
        cfg["grands_themes"]["liste"] = yaml.safe_load(lire(fichier_gt))
    return cfg


def prototypes_grands_themes(liste: list[dict[str, Any]], encodeur: Any) -> tuple[list[str], Any]:
    """Un vecteur par grand theme : moyenne normalisee des vecteurs de ses phrases d'exemple."""
    import numpy as np

    noms, protos = [], []
    for gt in liste:
        v = np.asarray(encodeur(gt["exemples"]), dtype=np.float32)
        v = v / np.linalg.norm(v, axis=1, keepdims=True)
        m = v.mean(axis=0)
        noms.append(gt["nom"])
        protos.append(m / np.linalg.norm(m))
    return noms, np.vstack(protos)


def attribuer_grands_themes(
    centres: dict[int, Any], noms: list[str], protos: Any, seuil: float, nom_divers: str
) -> dict[int, tuple[str, float]]:
    """Chaque sujet -> (grand theme le plus proche, similarite cosinus) ; Divers sous le seuil."""
    import numpy as np

    resultat = {}
    for topic, centre in centres.items():
        c = np.asarray(centre, dtype=np.float32)
        c = c / (np.linalg.norm(c) or 1.0)
        sims = protos @ c
        i = int(sims.argmax())
        sim = round(float(sims[i]), 4)
        resultat[topic] = (noms[i] if sim >= seuil else nom_divers, sim)
    return resultat


def charger_articles_fenetre(
    conn: Connection,
    maintenant: datetime,
    fenetre_heures: int = 24,
) -> tuple[list[dict[str, Any]], datetime, datetime]:
    """Recupere les articles propres publies dans la fenetre [maintenant - 24h, maintenant]."""
    debut = maintenant - timedelta(hours=fenetre_heures)
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, source, titre, extrait, publie_le
            FROM articles_propres
            WHERE publie_le >= %s AND publie_le <= %s
            ORDER BY publie_le ASC, id ASC
            """,
            (debut, maintenant),
        )
        articles = [
            {
                "id": row[0],
                "source": row[1],
                "titre": row[2],
                "extrait": row[3],
                "publie_le": row[4],
            }
            for row in cur.fetchall()
        ]
    return articles, debut, maintenant


def calculer_hash_entree(articles: list[dict[str, Any]]) -> str:
    """Empreinte SHA-256 deterministe du jeu d'articles en entree."""
    cles = sorted(f"{a['id']}:{a['titre']}" for a in articles)
    return hashlib.sha256("\n".join(cles).encode("utf-8")).hexdigest()[:16]


def calculer_metriques(
    vecteurs: Any,
    labels: list[int],
) -> dict[str, Any]:
    """Calcule nb_themes, taille_mediane, part_bruit et score silhouette."""
    n = len(labels)
    if n == 0:
        return {
            "nb_themes": 0,
            "taille_mediane": None,
            "part_bruit": None,
            "silhouette": None,
        }

    bruit = sum(1 for lbl in labels if lbl == -1)
    part_bruit = round(bruit / n, 4)

    comptes: dict[int, int] = {}
    for lbl in labels:
        if lbl != -1:
            comptes[lbl] = comptes.get(lbl, 0) + 1

    nb_themes = len(comptes)
    taille_mediane = float(statistics.median(comptes.values())) if comptes else 0.0

    silhouette: float | None = None
    indices_valides = [i for i, lbl in enumerate(labels) if lbl != -1]
    labels_valides = [labels[i] for i in indices_valides]
    if len(set(labels_valides)) >= 2 and len(indices_valides) > len(set(labels_valides)):
        import numpy as np
        from sklearn.metrics import silhouette_score

        matrice = np.asarray(vecteurs)[indices_valides]
        score = silhouette_score(matrice, labels_valides, metric="cosine")
        silhouette = round(float(score), 4)

    return {
        "nb_themes": nb_themes,
        "taille_mediane": taille_mediane,
        "part_bruit": part_bruit,
        "silhouette": silhouette,
    }


def executer_bertopic(
    textes: list[str],
    vecteurs: np.ndarray,
    config: dict[str, Any],
) -> tuple[list[int], list[float], dict[int, list[str]]]:
    """Execute UMAP + HDBSCAN + c-TF-IDF via BERTopic sur vecteurs pre-calcules."""
    from bertopic import BERTopic
    from hdbscan import HDBSCAN
    from sklearn.feature_extraction.text import CountVectorizer
    from umap import UMAP

    umap_cfg = config["umap"]
    hdb_cfg = config["hdbscan"]
    vec_cfg = config["vectorizer"]

    n_docs = len(textes)
    # Garde-fou si petit volume : n_neighbors doit rester < n_docs
    n_neighbors = min(int(umap_cfg["n_neighbors"]), max(2, n_docs - 1))
    n_components = min(int(umap_cfg["n_components"]), max(2, n_docs - 2))

    umap_model = UMAP(
        n_neighbors=n_neighbors,
        n_components=n_components,
        min_dist=float(umap_cfg["min_dist"]),
        metric=umap_cfg["metric"],
        random_state=int(umap_cfg["random_state"]),
    )
    hdbscan_model = HDBSCAN(
        min_cluster_size=int(hdb_cfg["min_cluster_size"]),
        min_samples=int(hdb_cfg["min_samples"]),
        metric=hdb_cfg["metric"],
        cluster_selection_method=hdb_cfg["cluster_selection_method"],
        prediction_data=True,
    )
    # Mots vides francais lus dans config/clustering.yaml (vectorizer.stop_words)
    vectorizer_model = CountVectorizer(
        ngram_range=tuple(vec_cfg["ngram_range"]),
        min_df=int(vec_cfg["min_df"]),
        stop_words=vec_cfg.get("stop_words") or None,
    )

    # language="french" : BERTopic a "english" par defaut, ce qui supprime tous les
    # caracteres hors A-Za-z0-9 (accents et apostrophes) avant le calcul des mots-cles.
    # Les embeddings sont deja fournis, ce parametre ne sert donc qu'a eviter ce nettoyage.
    topic_model = BERTopic(
        language="french",
        umap_model=umap_model,
        hdbscan_model=hdbscan_model,
        vectorizer_model=vectorizer_model,
        top_n_words=int(vec_cfg["top_n_words"]),
        calculate_probabilities=False,
        verbose=False,
    )

    topics, probs = topic_model.fit_transform(textes, embeddings=vecteurs)
    labels = [int(t) for t in topics]
    probas_brutes = probs if probs is not None else [1.0] * n_docs
    probas = [float(p) if p is not None else 1.0 for p in probas_brutes]

    mots_par_topic: dict[int, list[str]] = {}
    for topic_id in set(labels):
        if topic_id == -1:
            continue
        mots = topic_model.get_topic(topic_id) or []
        mots_par_topic[topic_id] = [mot for mot, _score in mots[: int(vec_cfg["top_n_words"])]]

    return labels, probas, mots_par_topic


def mots_cles_ctfidf(
    textes: list[str], labels: list[int], stop_words: list[str] | None, top_n: int
) -> dict[int, list[str]]:
    """Mots les plus propres a chaque groupe (c-TF-IDF, comme BERTopic) ; -1 compte comme
    un groupe a part, pour que les mots de tout le corpus ne remontent pas partout."""
    import numpy as np
    from sklearn.feature_extraction.text import CountVectorizer

    groupes = sorted(set(labels))
    docs = [" ".join(t for t, lbl in zip(textes, labels, strict=True) if lbl == g) for g in groupes]
    try:
        vec = CountVectorizer(stop_words=stop_words or None, token_pattern=r"(?u)\b\w\w\w+\b")
        comptes = vec.fit_transform(docs).toarray().astype(np.float64)
    except ValueError:  # aucun mot (CI : les textes sont des identifiants)
        return {}
    vocab = vec.get_feature_names_out()
    tf = comptes / np.maximum(comptes.sum(axis=1, keepdims=True), 1.0)
    idf = np.log(1.0 + comptes.sum(axis=1).mean() / np.maximum(comptes.sum(axis=0), 1.0))
    poids = tf * idf
    resultat = {}
    for ligne, g in enumerate(groupes):
        if g == -1:
            continue
        meilleurs = np.argsort(-poids[ligne])[:top_n]
        resultat[g] = [str(vocab[j]) for j in meilleurs if comptes[ligne, j] > 0]
    return resultat


_ELISION = re.compile(r"\b(?:[ldjnmstc]|qu|jusqu|lorsqu|puisqu)['’]", re.IGNORECASE)
_MAJUSCULE = re.compile(r"\b[A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ][\w-]{2,}")
_PREFIXE_TITRE = re.compile(
    r"^(?:(?:EN DIRECT|DIRECT|LIVE|VIDÉO|VIDEO|PHOTOS?|INFO|ENTRETIEN|PORTRAIT|ÉDITORIAL|"
    r"EDITORIAL|TRIBUNE|OPINION|SONDAGE|REPORTAGE|DOCUMENT|EXCLUSIF|ANALYSE)\b[\s.:,-]*)+",
)
_PREFIXE_LIEU = re.compile(r"^[A-ZÀ-Ý][\w'’ -]{1,30}\.\s+(?=\S)")


def entites(texte: str, stop_words: set[str] | None = None) -> set[str]:
    """Noms propres probables : mots qui commencent par une majuscule (hors mots vides).

    Volontairement simple (pas de modele de NER) : les mots frequents en debut de phrase
    (« Guerre », « Présidentielle ») sont neutralises ensuite par leur poids IDF.
    """
    stop = stop_words or set()
    mots = _MAJUSCULE.findall(_ELISION.sub(" ", texte or ""))
    return {m.lower() for m in mots if m.lower() not in stop}


def similarite_entites(ents: list[set[str]]) -> Any:
    """Matrice n x n : Jaccard pondere par l'IDF des noms propres partages.

    Partager « Sánchez » (rare) compte beaucoup ; partager « Présidentielle » (dans
    60 articles) compte peu. 0 entre deux articles sans nom propre.
    """
    import numpy as np

    n = len(ents)
    vocab: dict[str, int] = {}
    for e in ents:
        for mot in e:
            vocab.setdefault(mot, len(vocab))
    if not vocab:
        return np.zeros((n, n), dtype=np.float32)
    B = np.zeros((n, len(vocab)), dtype=np.float32)
    for i, e in enumerate(ents):
        for mot in e:
            B[i, vocab[mot]] = 1.0
    idf = np.log((1.0 + n) / (1.0 + B.sum(axis=0))) + 1.0
    W = B * idf
    inter = W @ B.T
    masse = W.sum(axis=1)
    union = masse[:, None] + masse[None, :] - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        sim = np.where(union > 0, inter / union, 0.0)
    return sim.astype(np.float32)


def fusionner_groupes(
    groupes: list[list[int]], X: Any, ents: list[set[str]], seuil: float, min_communes: int
) -> list[list[int]]:
    """Recolle les groupes d'une meme histoire coupee en deux.

    Deux groupes fusionnent si leurs centres sont proches (cosinus >= `seuil`) ET s'ils
    partagent au moins `min_communes` noms propres « cles » (presents dans au moins la moitie
    des articles de chaque groupe). Repete jusqu'a ce que plus rien ne fusionne.
    """
    import numpy as np

    def cles(idx: list[int]) -> set[str]:
        compte: dict[str, int] = {}
        for i in idx:
            for mot in ents[i]:
                compte[mot] = compte.get(mot, 0) + 1
        return {m for m, c in compte.items() if c * 2 >= len(idx)}

    groupes = [list(g) for g in groupes]
    while True:
        multi = [k for k, g in enumerate(groupes) if len(g) >= 2]
        if len(multi) < 2:
            return groupes
        centres = np.vstack([X[groupes[k]].mean(axis=0) for k in multi])
        centres /= np.maximum(np.linalg.norm(centres, axis=1, keepdims=True), 1e-12)
        sims = centres @ centres.T
        cle = {k: cles(groupes[k]) for k in multi}
        meilleur = None
        for a, b in zip(*np.where(np.triu(sims >= seuil, 1)), strict=True):
            ka, kb = multi[a], multi[b]
            if len(cle[ka] & cle[kb]) >= min_communes and (
                meilleur is None or sims[a, b] > meilleur[0]
            ):
                meilleur = (sims[a, b], ka, kb)
        if meilleur is None:
            return groupes
        _, ka, kb = meilleur
        groupes[ka] = groupes[ka] + groupes[kb]
        groupes.pop(kb)


def nettoyer_titre(titre: str) -> str:
    """« Savoie. EN DIRECT - Un restaurant… » -> « Un restaurant… »."""
    t = (titre or "").strip()
    for _ in range(2):
        t = _PREFIXE_TITRE.sub("", t).strip()
        t = _PREFIXE_LIEU.sub("", t).strip()
    return t[:1].upper() + t[1:] if t else (titre or "")


def choisir_titre(articles: list[dict[str, Any]], idx_par_centralite: list[int]) -> tuple[str, int]:
    """Titre de une : parmi les 5 articles les plus centraux, le premier qui n'est pas un
    direct, debarrasse de ses prefixes (lieu, rubrique, « VIDÉO »)."""
    candidats = idx_par_centralite[:5]
    for i in candidats:
        brut = articles[i].get("titre") or ""
        if re.match(r"^\s*(EN DIRECT|DIRECT|LIVE)\b", brut, re.IGNORECASE):
            continue
        propre = nettoyer_titre(brut)
        if 25 <= len(propre) <= 160:
            return propre, i
    i = candidats[0]
    return nettoyer_titre(articles[i].get("titre") or ""), i


def proba_meme_histoire(sim: Any, a: float, b: float) -> Any:
    """P(deux articles racontent la meme histoire | similarite cosinus) : regression
    logistique ajustee sur les paires annotees (scripts/poc_actualites.py)."""
    import numpy as np

    return 1.0 / (1.0 + np.exp(-(a * np.asarray(sim) + b)))


def score_confiance(X_groupe: Any, cfg: dict[str, float] | None) -> float | None:
    """Probabilite moyenne, sur toutes les paires d'articles du groupe, qu'ils racontent la
    meme histoire. 0,95 = sur 100 paires prises dans le groupe, ~95 sont de la meme histoire."""
    import numpy as np

    if not cfg or "a" not in cfg or len(X_groupe) < 2:
        return None
    sims = X_groupe @ X_groupe.T
    haut = sims[np.triu_indices(len(X_groupe), 1)]
    return round(float(proba_meme_histoire(haut, float(cfg["a"]), float(cfg["b"])).mean()), 4)


def niveau_confiance(score: float, seuils: dict[str, float] | None) -> str | None:
    """haute / moyenne / faible selon le score de confiance (seuils du POC)."""
    if not seuils:
        return None
    if score >= float(seuils["haute"]):
        return "haute"
    if score >= float(seuils["moyenne"]):
        return "moyenne"
    return "faible"


def grouper_articles(
    X: Any, ents: list[set[str]] | None, act: dict[str, Any]
) -> list[list[int]]:
    """Regroupement hierarchique (lien moyen) sur une distance qui melange :

    * le cosinus des vecteurs (le sens du texte) ;
    * si `poids_entites` > 0, les noms propres partages (meme personne, meme lieu).
    Puis, si `fusion` est configuree, recollage des groupes d'une meme histoire.
    """
    import numpy as np
    from sklearn.cluster import AgglomerativeClustering

    n = X.shape[0]
    if n < 2:
        return [[i] for i in range(n)]
    poids = float(act.get("poids_entites", 0.0))
    if poids > 0 and ents is not None:
        dist = (1.0 - poids) * (1.0 - X @ X.T) + poids * (1.0 - similarite_entites(ents))
        dist = np.clip((dist + dist.T) / 2.0, 0.0, None)
        np.fill_diagonal(dist, 0.0)
        labels = AgglomerativeClustering(
            n_clusters=None, metric="precomputed", linkage="average",
            distance_threshold=float(act["seuil_distance"]),
        ).fit_predict(dist)
    else:
        labels = AgglomerativeClustering(
            n_clusters=None, metric="cosine", linkage="average",
            distance_threshold=float(act["seuil_distance"]),
        ).fit_predict(X)
    par_groupe: dict[int, list[int]] = {}
    for i, g in enumerate(labels):
        par_groupe.setdefault(int(g), []).append(i)
    groupes = list(par_groupe.values())
    fusion = act.get("fusion")
    if fusion and ents is not None:
        groupes = fusionner_groupes(groupes, X, ents, float(fusion["seuil"]),
                                    int(fusion.get("noms_propres_communs", 1)))
    return groupes


def regrouper_actualites(
    articles: list[dict[str, Any]],
    matrice: Any,
    textes: list[str],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Les actualites du jour (version 3) : des groupes d'articles qui racontent la meme histoire.

    1. Regroupement par histoire (`grouper_articles`) : cosinus des vecteurs, melange aux
       noms propres partages (3.1.0), puis recollage des histoires coupees en deux (3.1.0).
    2. Une actualite = un groupe d'au moins `min_articles` articles venant d'au moins
       `min_sources` sources differentes : c'est ce que plusieurs redactions ont couvert.
    3. Classement par nombre de sources, puis d'articles ; on garde les `nb_max` premieres.
    Nom : un titre de une choisi parmi les articles les plus centraux (`choisir_titre`).
    Chaque actualite a un niveau de confiance (haute / moyenne / faible) tire de sa cohesion.
    Les autres articles (sujets isoles, peu repris) restent hors des actualites du jour.

    Les noms propres viennent de `article["entites"]` s'il est fourni (jeu de la CI), sinon
    du titre et de l'extrait.
    """
    import numpy as np

    act = config["actualites"]
    vec_cfg = config.get("vectorizer") or {}
    stop = set(vec_cfg.get("stop_words") or [])
    n = len(articles)
    X = np.asarray(matrice, dtype=np.float32)
    if n:
        X = X / np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-12)
    besoin_entites = float(act.get("poids_entites", 0.0)) > 0 or bool(act.get("fusion"))
    ents = None
    if besoin_entites:
        ents = [
            set(a["entites"]) if "entites" in a
            else entites(f"{a.get('titre') or ''} {a.get('extrait') or ''}", stop)
            for a in articles
        ]
    groupes = grouper_articles(X, ents, act)

    candidats = []
    for idx in groupes:
        sources = {articles[i].get("source") for i in idx} - {None}
        if len(idx) >= int(act["min_articles"]) and len(sources) >= int(act["min_sources"]):
            centre = X[idx].mean(axis=0)
            centre = centre / (np.linalg.norm(centre) or 1.0)
            sims = X[idx] @ centre
            ordre = [idx[k] for k in np.argsort(-sims, kind="stable")]
            candidats.append({
                "idx": idx,
                "nb_sources": len(sources),
                "cohesion": round(float(sims.mean()), 4),
                "score_confiance": score_confiance(X[idx], act.get("confiance")),
                "ordre": ordre,
            })
    candidats.sort(key=lambda c: (-c["nb_sources"], -len(c["idx"]), articles[c["ordre"][0]]["id"]))
    retenus = candidats[: int(act["nb_max"])]

    labels = [-1] * n
    for rang, c in enumerate(retenus, start=1):
        for i in c["idx"]:
            labels[i] = rang
    mots = mots_cles_ctfidf(textes, labels, vec_cfg.get("stop_words"),
                            int(vec_cfg.get("top_n_words", 5))) if retenus else {}

    themes, affectations = [], []
    for rang, c in enumerate(retenus, start=1):
        mc = mots.get(rang) or [f"actualite_{rang}"]
        if act.get("titre_de_une"):
            titre, i_titre = choisir_titre(articles, c["ordre"])
        else:
            i_titre = c["ordre"][0]
            titre = articles[i_titre].get("titre") or ""
        themes.append({
            "topic_num": rang,
            "nom": titre or " / ".join(mc[:3]),
            "mots_cles": mc,
            "taille": len(c["idx"]),
            "nb_sources": c["nb_sources"],
            "cohesion": c["cohesion"],
            "score_confiance": c["score_confiance"],
            "confiance": (niveau_confiance(c["score_confiance"], act.get("confiance"))
                          if c["score_confiance"] is not None else None),
            "article_central": articles[c["ordre"][0]]["id"],
            "article_titre": articles[i_titre]["id"],
        })
        centre = X[c["idx"]].mean(axis=0)
        centre = centre / (np.linalg.norm(centre) or 1.0)
        for i in c["idx"]:
            affectations.append({"article_id": articles[i]["id"], "topic_num": rang,
                                 "probabilite": round(float(X[i] @ centre), 4)})

    metriques = calculer_metriques(X, labels)
    tailles = [t["taille"] for t in themes]
    metriques["plus_gros_theme"] = round(max(tailles) / n, 4) if tailles else None
    metriques["cohesion_min"] = min((t["cohesion"] for t in themes), default=None)
    scores = [t["score_confiance"] for t in themes if t["score_confiance"] is not None]
    metriques["confiance_moyenne"] = round(sum(scores) / len(scores), 4) if scores else None
    metriques["nb_candidats"] = len(candidats)
    return {"metriques": metriques, "themes": themes, "affectations": affectations}


def regrouper(
    articles: list[dict[str, Any]],
    matrice: Any,
    textes: list[str],
    config: dict[str, Any],
    clusterer_fn: Any = None,
    encodeur: Any = None,
) -> dict[str, Any]:
    """Regroupe des vecteurs deja calcules : labels, metriques, themes nommes, affectations.

    `algorithme: actualites` (version 3) : les actualites du jour, voir `regrouper_actualites`.
    Sinon BERTopic (versions 1.x et 2.x, gardees pour pouvoir y revenir).

    Si la config a des `grands_themes` (version 2), chaque sujet est range dans un grand
    theme ; `encodeur` sert a vectoriser leurs phrases d'exemple (meme modele que les articles).

    Sans base ni modele d'embedding : la CI l'appelle sur le jeu de reference (vecteurs
    seuls, les identifiants servant de textes), le pipeline sur les articles de la fenetre.
    """
    if config.get("algorithme") == "actualites" and clusterer_fn is None:
        return regrouper_actualites(articles, matrice, textes, config)
    if len(articles) < 5:
        labels = [-1] * len(articles)
        probas = [0.0] * len(articles)
        mots_par_topic: dict[int, list[str]] = {}
    else:
        fn = clusterer_fn or executer_bertopic
        labels, probas, mots_par_topic = fn(textes, matrice, config)

    metriques = calculer_metriques(matrice, labels)

    tailles: dict[int, int] = {}
    affectations = []
    for art, lbl, prob in zip(articles, labels, probas, strict=True):
        if lbl != -1:
            tailles[lbl] = tailles.get(lbl, 0) + 1
            affectations.append({"article_id": art["id"], "topic_num": lbl, "probabilite": prob})

    themes = []
    for topic_num in sorted(tailles):
        mots = mots_par_topic.get(topic_num) or [f"theme_{topic_num}"]
        themes.append(
            {
                "topic_num": topic_num,
                "nom": " / ".join(mots[:3]),
                "mots_cles": mots,
                "taille": tailles[topic_num],
            }
        )
    metriques["plus_gros_theme"] = (
        round(max(tailles.values()) / len(articles), 4) if tailles and articles else None
    )

    gt_cfg = config.get("grands_themes") or {}
    if gt_cfg.get("liste") and themes:
        import numpy as np

        if encodeur is None:
            from gazette.embeddings import charger_encodeur_st

            encodeur, _ = charger_encodeur_st(config["embeddings"]["modele"])
        noms, protos = prototypes_grands_themes(gt_cfg["liste"], encodeur)
        vecs = np.asarray(matrice, dtype=np.float32)
        centres = {
            t["topic_num"]: vecs[[i for i, lbl in enumerate(labels) if lbl == t["topic_num"]]]
            .mean(axis=0)
            for t in themes
        }
        nom_divers = gt_cfg.get("nom_divers", "Divers")
        attribution = attribuer_grands_themes(
            centres, noms, protos, float(gt_cfg.get("seuil_divers", 0.3)), nom_divers
        )
        par_gt: dict[str, int] = {}
        for t in themes:
            t["grand_theme"], t["similarite_grand_theme"] = attribution[t["topic_num"]]
            par_gt[t["grand_theme"]] = par_gt.get(t["grand_theme"], 0) + t["taille"]
        ranges = sum(par_gt.values())
        metriques["nb_grands_themes"] = len(par_gt)
        metriques["plus_gros_grand_theme"] = round(max(par_gt.values()) / ranges, 4)
        metriques["part_divers"] = round(par_gt.get(nom_divers, 0) / ranges, 4)
    return {"metriques": metriques, "themes": themes, "affectations": affectations}


def regrouper_et_tracer(
    conn: Connection,
    config: dict[str, Any] | None = None,
    maintenant: datetime | None = None,
    encodeur: EncodeurFn | None = None,
    clusterer_fn: Any = None,
    version: str | None = None,
) -> dict[str, Any]:
    """Fenetre 24 h -> embeddings -> regroupement -> run trace dans runs_clustering.

    Les themes et les affectations sont gardes dans les artefacts du run ; ils ne sont
    copies dans `themes` / `articles_themes` qu'apres l'evaluation (`publier_themes`) :
    un run recale ne touche pas aux themes en base (TD 6).
    """
    import numpy as np

    cfg = config or charger_config()
    version = version or str(cfg.get("version", "inconnue"))
    now = maintenant or datetime.now(timezone.utc)
    run_id = f"cluster_{now.strftime('%Y%m%dT%H%M%SZ')}_v{version}"

    articles, debut, fin = charger_articles_fenetre(
        conn, now, fenetre_heures=int(cfg.get("fenetre_heures", 24))
    )
    hash_entree = calculer_hash_entree(articles)
    modele_embed = cfg["embeddings"]["modele"]
    batch_size = int(cfg["embeddings"].get("batch_size", 32))

    vecs_dict, stats_embed = obtenir_embeddings(
        conn, articles, modele=modele_embed, encodeur=encodeur, batch_size=batch_size
    )

    if articles:
        matrice = np.array([vecs_dict[a["id"]] for a in articles], dtype=np.float32)
    else:
        matrice = np.zeros((0, 1))
    resultat = regrouper(
        articles, matrice, [texte_article(a) for a in articles], cfg, clusterer_fn, encodeur
    )
    metriques = resultat["metriques"]

    artefacts = {
        "embeddings": stats_embed,
        "themes": resultat["themes"],
        "affectations": resultat["affectations"],
    }

    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO runs_clustering (
                run_id, execute_le, fenetre_debut, fenetre_fin, nb_articles, hash_entree,
                modele_embed, version_embed, algorithme, parametres,
                nb_themes, taille_mediane, part_bruit, silhouette, artefacts, version_modele
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                run_id,
                now,
                debut,
                fin,
                len(articles),
                hash_entree,
                modele_embed,
                stats_embed["version_embed"],
                cfg.get("algorithme", "bertopic"),
                Json(cfg),
                metriques["nb_themes"],
                metriques["taille_mediane"],
                metriques["part_bruit"],
                metriques["silhouette"],
                Json(artefacts),
                version,
            ),
        )

    return {
        "run_id": run_id,
        "version": version,
        "nb_articles": len(articles),
        "hash_entree": hash_entree,
        "embeddings": stats_embed,
        **metriques,
        "themes": resultat["themes"],
    }


def relier_actualites(
    nouvelles: list[dict[str, Any]],
    anciennes: list[dict[str, Any]],
    recouvrement_min: float = 0.3,
    mots_cles_min: float = 0.4,
) -> dict[int, dict[str, Any]]:
    """Relie chaque actualite du run a une actualite deja publiee (suivi d'un run a l'autre).

    `nouvelles` : {topic_num, articles (set), mots_cles}
    `anciennes` : {suivi_id, premiere_vue, taille, articles (set), mots_cles}, la plus
    recente d'abord. Deux actualites sont la meme histoire si elles partagent assez
    d'articles (recouvrement = communs / plus petit des deux, utile dans la journee) ou assez
    de mots-cles (Jaccard, utile d'un jour a l'autre quand les articles ont change).
    Chaque ancienne ne sert qu'une fois ; les meilleurs scores sont servis d'abord.
    """
    scores = []
    for n in nouvelles:
        for k, a in enumerate(anciennes):
            communs = len(n["articles"] & a["articles"])
            recouvrement = communs / max(min(len(n["articles"]), len(a["articles"])), 1)
            mn, ma = set(n["mots_cles"]), set(a["mots_cles"])
            jaccard = len(mn & ma) / len(mn | ma) if mn | ma else 0.0
            if recouvrement >= recouvrement_min or jaccard >= mots_cles_min:
                scores.append((max(recouvrement, jaccard), -k, n["topic_num"], k))
    liens: dict[int, dict[str, Any]] = {}
    prises: set[int] = set()
    for _score, _r, topic, k in sorted(scores, reverse=True):
        if topic in liens or k in prises:
            continue
        a = anciennes[k]
        liens[topic] = {"suivi_id": a["suivi_id"], "premiere_vue": a["premiere_vue"],
                        "taille_precedente": a["taille"]}
        prises.add(k)
    return liens


def _actualites_precedentes(cur: Any, run_id: str, heures: int = 72) -> list[dict[str, Any]]:
    """Dernier etat de chaque actualite publiee (runs v3) des `heures` precedentes."""
    cur.execute(
        """
        SELECT DISTINCT ON (COALESCE(t.suivi_id, 'A' || t.id))
               COALESCE(t.suivi_id, 'A' || t.id), COALESCE(t.premiere_vue, r.execute_le),
               t.taille, t.mots_cles,
               ARRAY(SELECT at.article_id FROM articles_themes at WHERE at.theme_id = t.id)
        FROM themes t JOIN runs_clustering r ON r.run_id = t.run_id
        WHERE t.nb_sources IS NOT NULL AND t.run_id <> %s
          AND r.execute_le > (SELECT execute_le FROM runs_clustering WHERE run_id = %s)
                             - make_interval(hours => %s)
        ORDER BY COALESCE(t.suivi_id, 'A' || t.id), t.id DESC
        """,
        (run_id, run_id, heures),
    )
    lignes = [
        {"suivi_id": s, "premiere_vue": p, "taille": n, "mots_cles": m or [], "articles": set(a)}
        for s, p, n, m, a in cur.fetchall()
    ]
    return sorted(lignes, key=lambda x: x["premiere_vue"], reverse=True)


def publier_themes(conn: Connection, run_id: str) -> int:
    """Copie les themes et affectations d'un run (artefacts) dans themes / articles_themes.

    Pour les actualites (v3), chaque actualite est reliee a celle qu'elle continue
    (`relier_actualites`) : meme `suivi_id`, meme date de premiere apparition.
    Idempotent : un run deja publie n'est pas reecrit. Renvoie le nombre de themes publies.
    """
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT 1 FROM themes WHERE run_id = %s LIMIT 1", (run_id,))
        if cur.fetchone():
            return 0
        cur.execute("SELECT artefacts, execute_le FROM runs_clustering WHERE run_id = %s",
                    (run_id,))
        ligne = cur.fetchone()
        if ligne is None:
            raise ValueError(f"run inconnu : {run_id}")
        artefacts, execute_le = ligne[0] or {}, ligne[1]
        themes = artefacts.get("themes", [])
        affectations = artefacts.get("affectations", [])

        liens: dict[int, dict[str, Any]] = {}
        if any(th.get("nb_sources") is not None for th in themes):
            articles_de: dict[int, set] = {}
            for aff in affectations:
                articles_de.setdefault(aff["topic_num"], set()).add(aff["article_id"])
            nouvelles = [{"topic_num": th["topic_num"], "mots_cles": th["mots_cles"],
                          "articles": articles_de.get(th["topic_num"], set())} for th in themes]
            liens = relier_actualites(nouvelles, _actualites_precedentes(cur, run_id))

        ids_theme: dict[int, int] = {}
        for th in themes:
            lien = liens.get(th["topic_num"])
            actu = th.get("nb_sources") is not None
            cur.execute(
                """
                INSERT INTO themes (run_id, topic_num, nom, mots_cles, taille, grand_theme,
                                    similarite_grand_theme, nb_sources, cohesion,
                                    article_central, confiance, score_confiance, suivi_id,
                                    premiere_vue, taille_precedente)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (run_id, th["topic_num"], th["nom"], th["mots_cles"], th["taille"],
                 th.get("grand_theme"), th.get("similarite_grand_theme"),
                 th.get("nb_sources"), th.get("cohesion"), th.get("article_central"),
                 th.get("confiance"), th.get("score_confiance"),
                 lien["suivi_id"] if lien else (f"{run_id}#{th['topic_num']}" if actu else None),
                 lien["premiere_vue"] if lien else (execute_le if actu else None),
                 lien["taille_precedente"] if lien else None),
            )
            ids_theme[th["topic_num"]] = cur.fetchone()[0]
        for aff in affectations:
            cur.execute(
                """
                INSERT INTO articles_themes (article_id, theme_id, run_id, probabilite)
                VALUES (%s, %s, %s, %s)
                """,
                (aff["article_id"], ids_theme[aff["topic_num"]], run_id, aff["probabilite"]),
            )
    return len(ids_theme)


def main() -> None:
    """Un cycle complet a la main : regroupement, evaluation, promotion, publication."""
    from gazette.cycle import executer_cycle
    from gazette.db import connexion
    from gazette.migrations import appliquer

    with connexion(autocommit=True) as conn:
        appliquer(conn)
    with connexion() as conn:
        bilan = executer_cycle(conn)
    print(json.dumps(bilan, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
