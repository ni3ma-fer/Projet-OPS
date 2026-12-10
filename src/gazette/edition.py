"""Édition du matin (TD 7) : la page HTML que la gazette livre chaque jour.

Chaîne : thèmes et articles en base -> ``construire_edition`` (choix des articles, fonctions
pures testées) -> ``rendre_html`` (gabarit, structure documentée dans docs/donnees.md) ->
brouillon -> contrôles en sortie (gazette.controles_sortie) -> ``publier`` (archive datée +
page courante). La publication ne se fait que par ``gazette.livraison``, après les contrôles.

Règles d'affichage (v1) :
  * thèmes du dernier run publié, dans l'ordre de ``rang`` (le plus gros d'abord) ;
  * par thème, 3 à 5 articles, au plus un par source, les mieux classés d'abord (probabilité
    d'appartenance, puis les plus récents) ; un thème qui n'atteint pas 3 articles est écarté
    et tracé dans ``themes_ecartes`` ;
  * seuls les articles publiés depuis moins de 24 h au moment de la génération sont retenus ;
  * un même titre n'est affiché qu'une fois (deux journaux peuvent publier le même) ;
  * un même lien n'apparaît qu'une fois dans l'édition ; les paramètres de suivi publicitaire
    (utm_*, at_*, ns_*, fbclid...) sont retirés des liens.

    python -m gazette.edition              (génère le brouillon du jour, sans rien publier)
    python -m gazette.livraison --publier  (génère, contrôle, puis publie si tout passe)
"""

from __future__ import annotations

import argparse
import html
import os
import tempfile
import time
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from gazette.normalisation import cle_titre

SCHEMA_VERSION = "1.0"
NB_THEMES_MAX = 15
NB_ARTICLES_MIN = 3
NB_ARTICLES_MAX = 5
FRAICHEUR_HEURES = 24

_SUIVI_PREFIXES = ("utm_", "at_", "ns_")
_SUIVI_NOMS = frozenset({"fbclid", "gclid", "xtor", "xtcr", "xts"})

JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MOIS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)


# ---- Modèle de données de l'édition ----
@dataclass(frozen=True)
class Article:
    titre: str
    lien: str
    source: str
    type_source: str  # "PQN", "PQR" ou "inconnu"
    publie_le: datetime
    probabilite: float | None = None


@dataclass(frozen=True)
class Theme:
    rang: int
    titre: str
    mots_cles: tuple[str, ...]
    taille: int
    articles: tuple[Article, ...] = ()


@dataclass(frozen=True)
class Couverture:
    nb_articles: int
    nb_sources_pqn: int
    nb_sources_pqr: int
    fenetre_heures: int
    genere_le: datetime
    version_modele: str
    run_id: str


@dataclass(frozen=True)
class Edition:
    date: date
    themes: tuple[Theme, ...]
    couverture: Couverture
    themes_ecartes: tuple[int, ...] = field(default=())

    @property
    def nb_articles_affiches(self) -> int:
        return sum(len(t.articles) for t in self.themes)


# ---- Liens ----
def lien_valide(lien: str) -> bool:
    """Seuls les liens http(s) complets sont affichés (jamais ``javascript:`` ni lien relatif)."""
    morceaux = urlsplit(lien)
    return morceaux.scheme in ("http", "https") and bool(morceaux.netloc)


def nettoyer_lien(lien: str) -> str:
    """Retire les paramètres de suivi ; un lien sans suivi est rendu tel quel."""
    morceaux = urlsplit(lien)
    if not morceaux.query:
        return lien
    parametres = parse_qsl(morceaux.query, keep_blank_values=True)
    gardes = [
        (cle, valeur)
        for cle, valeur in parametres
        if not cle.lower().startswith(_SUIVI_PREFIXES) and cle.lower() not in _SUIVI_NOMS
    ]
    if len(gardes) == len(parametres):
        return lien
    return urlunsplit(morceaux._replace(query=urlencode(gardes)))


# ---- Choix des articles (fonctions pures) ----
def choisir_articles(
    candidats: list[Article] | tuple[Article, ...],
    nb_max: int = NB_ARTICLES_MAX,
    liens_vus: set[str] | None = None,
    titres_vus: set[str] | None = None,
) -> list[Article]:
    """Au plus ``nb_max`` articles, un par source, les mieux classés puis les plus récents."""
    liens_vus = liens_vus if liens_vus is not None else set()
    classes = sorted(
        candidats,
        key=lambda a: (-(a.probabilite if a.probabilite is not None else 0.0),
                       -a.publie_le.timestamp()),
    )
    sources: set[str] = set()
    titres = set(titres_vus or ())
    choisis: list[Article] = []
    for article in classes:
        if len(choisis) == nb_max:
            break
        if article.source in sources or article.lien in liens_vus:
            continue
        if not lien_valide(article.lien) or cle_titre(article.titre) in titres:
            continue
        sources.add(article.source)
        titres.add(cle_titre(article.titre))
        choisis.append(article)
    return choisis


def construire_edition(
    themes: list[Theme],
    couverture: Couverture,
    jour: date,
    nb_min: int = NB_ARTICLES_MIN,
    nb_max: int = NB_ARTICLES_MAX,
    fraicheur_heures: float = FRAICHEUR_HEURES,
) -> Edition:
    """Applique les règles d'affichage : un thème trop pauvre est écarté, pas publié vide.

    Fraîcheur : le regroupement date de la dernière demi-heure, l'édition de 7 h peut donc
    lui être postérieure ; un article de la fenêtre du run peut avoir dépassé 24 h entre-temps.
    On ne retient que les articles publiés depuis moins de ``fraicheur_heures`` à la génération.
    """
    liens_vus: set[str] = set()
    titres_vus: set[str] = set()
    retenus: list[Theme] = []
    ecartes: list[int] = []
    limite = couverture.genere_le - timedelta(hours=fraicheur_heures)
    for theme in themes:
        frais = [a for a in theme.articles if a.publie_le >= limite]
        articles = choisir_articles(frais, nb_max, liens_vus, titres_vus)
        if len(articles) < nb_min:
            ecartes.append(theme.rang)
            continue
        liens_vus.update(a.lien for a in articles)
        titres_vus.update(cle_titre(a.titre) for a in articles)
        retenus.append(replace(theme, articles=tuple(articles)))
    return Edition(jour, tuple(retenus), couverture, tuple(ecartes))


# ---- Lecture de la base ----
def charger_donnees(conn, nb_themes_max: int = NB_THEMES_MAX) -> tuple[list[Theme], dict[str, Any]]:
    """Thèmes affichés du dernier run publié, avec tous leurs articles candidats."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT r.run_id, r.fenetre_debut, r.fenetre_fin, r.nb_articles,
                   COALESCE(r.version_modele, 'inconnue')
            FROM runs_clustering r
            WHERE r.run_id = (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
            """
        )
        run = cur.fetchone()
        if run is None:
            raise LookupError("aucun thème en base : rien à publier")
        run_id, debut, fin, nb_articles, version = run

        cur.execute(
            """
            SELECT id, rang, COALESCE(titre, nom), mots_cles, taille
            FROM themes
            WHERE run_id = %s AND COALESCE(affiche, true)
            ORDER BY rang NULLS LAST, taille DESC, id
            LIMIT %s
            """,
            (run_id, nb_themes_max),
        )
        lignes_themes = cur.fetchall()

        cur.execute(
            """
            SELECT at.theme_id, a.source, COALESCE(s.type, 'inconnu'), a.titre, a.lien,
                   a.publie_le, at.probabilite
            FROM articles_themes at
            JOIN articles_propres a ON a.id = at.article_id
            LEFT JOIN sources s ON s.nom = a.source
            WHERE at.run_id = %s AND at.theme_id = ANY(%s)
            """,
            (run_id, [ligne[0] for ligne in lignes_themes]),
        )
        par_theme: dict[int, list[Article]] = {}
        for theme_id, source, type_source, titre, lien, publie_le, proba in cur.fetchall():
            par_theme.setdefault(theme_id, []).append(
                Article(titre, nettoyer_lien(lien), source, type_source, publie_le, proba)
            )

        cur.execute(
            """
            SELECT s.type, count(DISTINCT a.source)
            FROM articles_propres a JOIN sources s ON s.nom = a.source
            WHERE a.publie_le >= %s AND a.publie_le <= %s
            GROUP BY s.type
            """,
            (debut, fin),
        )
        par_type = dict(cur.fetchall())

    themes = [
        Theme(rang or position, titre, tuple(mots_cles or ()), taille,
              tuple(par_theme.get(theme_id, ())))
        for position, (theme_id, rang, titre, mots_cles, taille) in enumerate(lignes_themes, 1)
    ]
    infos = {
        "run_id": run_id,
        "version_modele": version,
        "nb_articles": nb_articles,
        "fenetre_heures": round((fin - debut).total_seconds() / 3600),
        "nb_sources_pqn": par_type.get("PQN", 0),
        "nb_sources_pqr": par_type.get("PQR", 0),
    }
    return themes, infos


def fuseau_paris() -> tzinfo:
    """Europe/Paris ; UTC si la base des fuseaux est absente (Windows sans ``tzdata``)."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("Europe/Paris")
    except (ImportError, KeyError):
        return timezone.utc


def generer(
    conn,
    maintenant: datetime | None = None,
    fuseau: tzinfo | None = None,
    fraicheur_heures: float = FRAICHEUR_HEURES,
) -> Edition:
    """Lit la base et construit l'édition du jour (rien n'est écrit ni publié)."""
    maintenant = maintenant or datetime.now(timezone.utc)
    fuseau = fuseau or fuseau_paris()
    themes, infos = charger_donnees(conn)
    couverture = Couverture(genere_le=maintenant, **infos)
    jour = maintenant.astimezone(fuseau).date()
    return construire_edition(themes, couverture, jour, fraicheur_heures=fraicheur_heures)


# ---- Rendu HTML ----
_CSS = """
    :root { color-scheme: light dark; --fond:#fbfaf7; --texte:#1c1c1c; --discret:#666; --trait:#d9d5cb; --lien:#0b4f8a; }
    @media (prefers-color-scheme: dark) { :root { --fond:#16181a; --texte:#e8e6e1; --discret:#9a9a9a; --trait:#34383b; --lien:#7db4ee; } }
    body { margin:0; background:var(--fond); color:var(--texte); font:16px/1.5 Georgia, "Times New Roman", serif; }
    main { max-width:46rem; margin:0 auto; padding:2rem 1rem 3rem; }
    h1 { font-size:2rem; margin:0; }
    .date { color:var(--discret); margin:.25rem 0 2rem; }
    .theme { border-top:1px solid var(--trait); padding:1.25rem 0; }
    .theme-titre { font-size:1.2rem; margin:0 0 .25rem; }
    .theme-meta { color:var(--discret); font:.85rem system-ui, sans-serif; margin:0 0 .75rem; }
    .articles { margin:0; padding-left:1.1rem; }
    .article { margin:.35rem 0; }
    .article a { color:var(--lien); }
    .source { color:var(--discret); font:.8rem system-ui, sans-serif; white-space:nowrap; }
    .couverture { border-top:2px solid var(--trait); margin-top:2rem; padding-top:1rem; color:var(--discret); font:.85rem system-ui, sans-serif; }
    .couverture dl { display:grid; grid-template-columns:max-content 1fr; gap:.15rem 1rem; margin:0; }
    .couverture dt { font-weight:600; }
    .couverture dd { margin:0; }
"""


def date_longue(jour: date) -> str:
    """« lundi 7 décembre 2026 » (sans dépendre de la locale du système)."""
    numero = "1er" if jour.day == 1 else str(jour.day)
    return f"{JOURS[jour.weekday()]} {numero} {MOIS[jour.month - 1]} {jour.year}"


def _article_html(article: Article) -> str:
    esc = html.escape
    return (
        f'      <li class="article"><a href="{esc(article.lien)}" rel="noopener">'
        f"{esc(article.titre)}</a> "
        f'<span class="source" data-type="{esc(article.type_source)}">{esc(article.source)}</span>'
        "</li>"
    )


def _theme_html(position: int, theme: Theme) -> str:
    esc = html.escape
    meta = f"Thème {position} · {theme.taille} articles"
    if theme.mots_cles:
        meta += f" · mots-clés : {', '.join(theme.mots_cles)}"
    articles = "\n".join(_article_html(a) for a in theme.articles)
    return (
        f'  <section class="theme" data-rang="{position}">\n'
        f'    <h2 class="theme-titre">{esc(theme.titre)}</h2>\n'
        f'    <p class="theme-meta">{esc(meta)}</p>\n'
        f'    <ol class="articles">\n{articles}\n    </ol>\n'
        "  </section>"
    )


def rendre_html(edition: Edition, fuseau: tzinfo | None = None) -> str:
    """La page complète. Tout texte venant des flux est échappé."""
    esc = html.escape
    fuseau = fuseau or fuseau_paris()
    cov = edition.couverture
    titre_date = date_longue(edition.date)
    genere = cov.genere_le.astimezone(fuseau).strftime("%Y-%m-%d %H:%M")
    themes = "\n\n".join(_theme_html(i, t) for i, t in enumerate(edition.themes, 1))
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="gazette-schema" content="{SCHEMA_VERSION}">
  <title>La gazette — {esc(titre_date)}</title>
  <style>{_CSS}  </style>
</head>
<body>
<main class="edition" data-date="{edition.date.isoformat()}" data-run-id="{esc(cov.run_id)}">
  <h1>La gazette</h1>
  <p class="date">Édition du {esc(titre_date)}</p>

{themes}

  <footer class="couverture">
    <dl>
      <dt>Articles</dt><dd>{cov.nb_articles} (fenêtre de {cov.fenetre_heures} h)</dd>
      <dt>Sources</dt><dd>{cov.nb_sources_pqn} PQN, {cov.nb_sources_pqr} PQR</dd>
      <dt>Générée le</dt><dd>{genere} ({esc(str(fuseau))})</dd>
      <dt>Version du modèle</dt><dd>{esc(cov.version_modele)}</dd>
      <dt>Run</dt><dd>{esc(cov.run_id)}</dd>
    </dl>
  </footer>
</main>
</body>
</html>
"""


# ---- Brouillon, archive, URL stable ----
def dossier_editions() -> Path:
    return Path(os.getenv("EDITIONS_DIR") or os.getenv("OUTPUT_DIR") or "data/editions")


def chemin_brouillon(dossier: Path, jour: date) -> Path:
    return dossier / "brouillons" / f"{jour.isoformat()}.html"


def chemin_archive(dossier: Path, jour: date) -> Path:
    return dossier / f"{jour.isoformat()}.html"


def chemin_courant(dossier: Path) -> Path:
    """L'URL stable : toujours l'édition du jour la plus récente."""
    return dossier / "index.html"


def _ecrire_atomique(chemin: Path, contenu: str) -> None:
    """Écrit puis renomme : un lecteur ne voit jamais une page à moitié écrite."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=chemin.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(contenu)
        os.chmod(tmp, 0o644)  # mkstemp crée en 0600 : illisible par les autres conteneurs
        os.replace(tmp, chemin)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def ecrire_brouillon(contenu: str, jour: date, dossier: Path) -> Path:
    chemin = chemin_brouillon(dossier, jour)
    _ecrire_atomique(chemin, contenu)
    return chemin


def publier(jour: date, dossier: Path, force: bool = False) -> Path:
    """Brouillon -> archive datée + page courante. Une édition archivée n'est pas écrasée."""
    brouillon = chemin_brouillon(dossier, jour)
    if not brouillon.exists():
        raise FileNotFoundError(f"pas de brouillon pour le {jour.isoformat()} : {brouillon}")
    cible = chemin_archive(dossier, jour)
    if cible.exists() and not force:
        raise FileExistsError(f"l'édition du {jour.isoformat()} est déjà archivée : {cible}")
    contenu = brouillon.read_text(encoding="utf-8")
    _ecrire_atomique(cible, contenu)
    _ecrire_atomique(chemin_courant(dossier), contenu)
    return cible


def bilan(edition: Edition, duree_s: float) -> dict[str, Any]:
    """Une ligne de journal : ce que l'édition contient et ce qui a été écarté."""
    return {
        "evenement": "edition_generee",
        "date": edition.date.isoformat(),
        "run_id": edition.couverture.run_id,
        "version_modele": edition.couverture.version_modele,
        "nb_themes": len(edition.themes),
        "nb_articles_affiches": edition.nb_articles_affiches,
        "themes_ecartes": list(edition.themes_ecartes),
        "duree_s": round(duree_s, 2),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Génère le brouillon de l'édition du jour.")
    parser.add_argument("--dossier", type=Path, default=None, help="défaut : EDITIONS_DIR")
    args = parser.parse_args(argv)

    from gazette.db import connexion
    from gazette.journal import journaliser

    dossier = args.dossier or dossier_editions()
    debut = time.monotonic()
    with connexion() as conn:
        edition = generer(conn)
    ecrire_brouillon(rendre_html(edition), edition.date, dossier)
    journaliser(bilan(edition, time.monotonic() - debut))


if __name__ == "__main__":
    main()
