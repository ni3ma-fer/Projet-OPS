"""Vectorisation des articles propres avec cache PostgreSQL (TD 5)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from psycopg import Connection

EncodeurFn = Callable[[list[str]], list[list[float]]]


def texte_article(article: dict[str, Any]) -> str:
    """Construit le texte d'entree (titre + extrait) pour l'embedding."""
    titre = (article.get("titre") or "").strip()
    extrait = (article.get("extrait") or "").strip()
    return f"{titre} : {extrait}" if extrait else titre


def charger_encodeur_st(modele: str, batch_size: int = 32) -> tuple[EncodeurFn, str]:
    """Charge un modele SentenceTransformers et renvoie (fonction_encode, version)."""
    import sentence_transformers
    from sentence_transformers import SentenceTransformer

    st = SentenceTransformer(modele)
    version = getattr(sentence_transformers, "__version__", "inconnue")

    def _encoder(textes: list[str]) -> list[list[float]]:
        if not textes:
            return []
        vecs = st.encode(textes, batch_size=batch_size, show_progress_bar=False)
        return [v.tolist() for v in vecs]

    return _encoder, version


def lire_cache_embeddings(
    conn: Connection,
    article_ids: Sequence[str],
    modele: str,
) -> dict[str, list[float]]:
    """Lit les vecteurs deja en cache pour (article_id, modele)."""
    if not article_ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT article_id, vecteur
            FROM embeddings
            WHERE modele = %s AND article_id = ANY(%s)
            """,
            (modele, list(article_ids)),
        )
        return {row[0]: list(row[1]) for row in cur.fetchall()}


def ecrire_cache_embeddings(
    conn: Connection,
    vecteurs: dict[str, list[float]],
    modele: str,
) -> None:
    """Persiste les nouveaux vecteurs dans la table embeddings (idempotent)."""
    if not vecteurs:
        return
    with conn.cursor() as cur:
        for article_id, vec in vecteurs.items():
            cur.execute(
                """
                INSERT INTO embeddings (article_id, modele, dimension, vecteur)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (article_id, modele) DO NOTHING
                """,
                (article_id, modele, len(vec), vec),
            )


def obtenir_embeddings(
    conn: Connection,
    articles: Sequence[dict[str, Any]],
    modele: str,
    encodeur: EncodeurFn | None = None,
    batch_size: int = 32,
) -> tuple[dict[str, list[float]], dict[str, Any]]:
    """Renvoie les vecteurs de tous les articles en reutilisant le cache en base."""
    ids = [a["id"] for a in articles]
    cache = lire_cache_embeddings(conn, ids, modele)
    manquants = [a for a in articles if a["id"] not in cache]

    version = "cache"
    if manquants:
        if encodeur is None:
            encodeur, version = charger_encodeur_st(modele, batch_size=batch_size)
        else:
            version = "custom"
        textes = [texte_article(a) for a in manquants]
        nouveaux_vecs = encodeur(textes)
        nouveaux = {
            art["id"]: [float(x) for x in vec]
            for art, vec in zip(manquants, nouveaux_vecs, strict=True)
        }
        ecrire_cache_embeddings(conn, nouveaux, modele)
        cache.update(nouveaux)

    stats = {
        "nb_total": len(articles),
        "nb_cache": len(articles) - len(manquants),
        "nb_calcules": len(manquants),
        "version_embed": version,
    }
    return cache, stats