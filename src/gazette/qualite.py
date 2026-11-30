"""Nettoyage et contrôle qualité des articles bruts (TD 4).

Lit les fichiers JSONL dans <RAW_DATA_DIR>/articles_bruts/dt=*/,
applique la normalisation et les règles d'exclusion R00 à R11,
persiste les articles propres dans PostgreSQL et produit un rapport chiffré.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import psycopg
from psycopg.types.json import Jsonb

from gazette.db import connexion
from gazette.stockage import racine_brut

RE_BALISES_HTML = re.compile(r"<[^>]+>")
RE_ESPACES = re.compile(r"\s+")
RE_PREFIXE_QUIZ = re.compile(r"^quiz\s*[\.:\-\u2013\u2014\s]", re.IGNORECASE)
RE_PREFIXE_FORMAT = re.compile(
    r"^(podcast|vid[ée]o|photos?)\s*[\.:\-\u2013\u2014\s]", re.IGNORECASE
)
RE_PREFIXE_RUBRIQUE_TITRE = re.compile(r"^[a-zà-ÿ0-9\s'-]{2,25}\.\s+", re.IGNORECASE)

PARAMS_TRACKING = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "xtor", "at_medium", "at_campaign", "fbclid", "gclid", "ref",
}

RUBRIQUES_EXCLUES = {"insolite", "people", "programme tv", "horoscope", "jeux"}
RUBRIQUES_LIFESTYLE = {"o2 week-end", "'o2 week-end'", "guide d'achat", "shopping", "bons plans"}


@dataclass
class RapportQualite:
    run_id: str
    fenetre_debut: datetime
    fenetre_fin: datetime
    nb_bruts_lus: int = 0
    nb_retenus: int = 0
    nb_rejetes: int = 0
    rejets_par_regle: Counter = field(default_factory=Counter)
    rejets_par_source: Counter = field(default_factory=Counter)

    def enregistrer_rejet(self, regle: str, slug: str) -> None:
        self.nb_rejetes += 1
        self.rejets_par_regle[regle] += 1
        self.rejets_par_source[slug] += 1

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "fenetre_debut": self.fenetre_debut.isoformat(),
            "fenetre_fin": self.fenetre_fin.isoformat(),
            "nb_bruts_lus": self.nb_bruts_lus,
            "nb_retenus": self.nb_retenus,
            "nb_rejetes": self.nb_rejetes,
            "rejets_par_regle": dict(sorted(self.rejets_par_regle.items())),
            "rejets_par_source": dict(sorted(self.rejets_par_source.items())),
        }


# ---- Normalisation ----
def nettoyer_texte(texte: str | None) -> str:
    """Supprime les balises HTML, decode les entites et normalise les espaces."""
    if not texte:
        return ""
    sans_html = RE_BALISES_HTML.sub(" ", texte)
    decode = html.unescape(sans_html)
    return RE_ESPACES.sub(" ", decode).strip()


def normaliser_url(url: str | None) -> str:
    """Nettoie les parametres de tracking et le fragment d'une URL."""
    if not url:
        return ""
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    params_propres = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in PARAMS_TRACKING and not k.lower().startswith("utm_")
    ]
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/") or "/",
            "",
            urlencode(params_propres, doseq=True),
            "",  # suppression du fragment #...
        )
    )


def normaliser_titre_comparaison(titre: str) -> str:
    """Normalise un titre pour la deduplication (casse, accents, ponctuation, prefixe)."""
    t = RE_PREFIXE_RUBRIQUE_TITRE.sub("", titre.strip())
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower()
    t = re.sub(r"[^\w\s]", " ", t)
    return RE_ESPACES.sub(" ", t).strip()


def empreinte_titre(titre_norm: str) -> str:
    return hashlib.sha256(titre_norm.encode("utf-8")).hexdigest()[:32]


def tokens_jaccard(titre_norm: str) -> set[str]:
    return {mot for mot in titre_norm.split() if len(mot) > 2}


def similarite_jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ---- Règles d'évaluation (R00 à R06) ----
def evaluer_regles_unitaire(
    item: dict,
    maintenant: datetime,
    heures: int = 24,
) -> tuple[str | None, dict | None]:
    """Evalue R00 a R06 sur un item brut. Renvoie (code_regle, None) ou (None, article_normalise)."""
    slug = (item.get("_slug") or item.get("source") or "").strip()
    titre = nettoyer_texte(item.get("titre"))
    resume = nettoyer_texte(item.get("resume"))
    rubrique = nettoyer_texte(item.get("rubrique"))
    url_canon = normaliser_url(item.get("lien"))

    # R00 : integrite minimale & date valide
    if not slug or len(titre) < 15 or not url_canon or not item.get("publie_le"):
        return "R00_integrite_minimale", None
    try:
        publie_le = datetime.fromisoformat(item["publie_le"])
        if publie_le.tzinfo is None:
            publie_le = publie_le.replace(tzinfo=timezone.utc)
        else:
            publie_le = publie_le.astimezone(timezone.utc)
    except ValueError:
        return "R00_integrite_minimale", None

    if publie_le > maintenant + timedelta(minutes=15):
        return "R00_integrite_minimale", None

    # R01 : fenetre temporelle 24 h
    if publie_le < maintenant - timedelta(hours=heures):
        return "R01_hors_fenetre_24h", None

    # R02 : programme TV
    parsed = urlparse(url_canon)
    if "tvmag." in parsed.netloc or "/programme-tv/" in parsed.path:
        return "R02_programme_tv", None

    # R03 : jeux / quiz
    if RE_PREFIXE_QUIZ.match(titre):
        return "R03_jeux_quiz", None

    # R04 : formats non textuels (podcast, video, photos)
    if RE_PREFIXE_FORMAT.match(titre):
        return "R04_format_non_textuel", None

    # R05 & R06 : rubriques exclues et lifestyle/commercial
    rubrique_low = rubrique.lower()
    if rubrique_low in RUBRIQUES_EXCLUES:
        return "R05_rubrique_exclue", None
    if rubrique_low in RUBRIQUES_LIFESTYLE:
        return "R06_lifestyle_commercial", None

    collecte_raw = item.get("recupere_le")
    collecte_le = (
        datetime.fromisoformat(collecte_raw).astimezone(timezone.utc)
        if collecte_raw
        else maintenant
    )

    titre_norm = normaliser_titre_comparaison(titre)
    return None, {
        "source_slug": slug,
        "titre": titre,
        "titre_normalise": titre_norm,
        "resume": resume or None,
        "rubrique": rubrique or None,
        "url_canonique": url_canon,
        "empreinte_titre": empreinte_titre(titre_norm),
        "publie_le": publie_le,
        "collecte_le": collecte_le,
    }


# ---- Lecture du brut ----
def charger_bruts(racine: Path, maintenant: datetime, heures: int = 24) -> list[dict]:
    """Charge les lignes JSONL des dossiers dt=... pertinents sur les dernieres `heures` h."""
    jours_valides = {
        f"dt={(maintenant - timedelta(days=offset)):%Y-%m-%d}"
        for offset in range((heures // 24) + 2)
    }
    articles: list[dict] = []
    if not racine.exists():
        return articles

    for dossier in sorted(racine.glob("dt=*")):
        if dossier.name not in jours_valides:
            continue
        for fichier in sorted(dossier.glob("*.jsonl")):
            slug = fichier.stem
            with fichier.open(encoding="utf-8") as f:
                for ligne in f:
                    if not ligne.strip():
                        continue
                    item = json.loads(ligne)
                    item["_slug"] = slug
                    articles.append(item)
    return articles


# ---- Pipeline complet + Persistance PostgreSQL ----
def nettoyer_et_persister(
    conn: psycopg.Connection,
    racine: Path | None = None,
    maintenant: datetime | None = None,
    run_id: str | None = None,
    heures: int = 24,
    seuil_jaccard: float = 0.85,
) -> RapportQualite:
    """Execute le nettoyage complet et persiste articles propres + rapport en base."""
    maintenant = (maintenant or datetime.now(timezone.utc)).astimezone(timezone.utc)
    racine = racine or racine_brut()
    run_id = run_id or f"qualite_{maintenant:%Y%m%dT%H%M%SZ}"

    rapport = RapportQualite(
        run_id=run_id,
        fenetre_debut=maintenant - timedelta(hours=heures),
        fenetre_fin=maintenant,
    )

    bruts = charger_bruts(racine, maintenant, heures=heures)
    rapport.nb_bruts_lus = len(bruts)

    # Tri chronologique pour garder la premiere publication en cas de reprise syndiquee
    bruts.sort(key=lambda x: x.get("publie_le") or "")

    urls_vues: set[str] = set()
    empreintes_vues: dict[str, dict] = {}
    tokens_retenus: list[tuple[str, set[str]]] = []
    articles_retenus: list[dict] = []

    for item in bruts:
        slug = item.get("_slug") or item.get("source") or "inconnu"
        regle, propre = evaluer_regles_unitaire(item, maintenant, heures=heures)
        if regle or propre is None:
            rapport.enregistrer_rejet(regle or "R00_integrite_minimale", slug)
            continue

        # R10 : doublon exact (meme URL canonique ou meme empreinte de titre)
        if propre["url_canonique"] in urls_vues:
            rapport.enregistrer_rejet("R10_doublon_exact", slug)
            continue

        emp = propre["empreinte_titre"]
        if emp in empreintes_vues:
            empreintes_vues[emp]["nb_reprises"] += 1
            rapport.enregistrer_rejet("R10_doublon_exact", slug)
            continue

        # R11 : doublon approximatif (Jaccard >= seuil_jaccard)
        toks = tokens_jaccard(propre["titre_normalise"])
        emp_proche = next(
            (
                e
                for e, t_exist in tokens_retenus
                if similarite_jaccard(toks, t_exist) >= seuil_jaccard
            ),
            None,
        )
        if emp_proche is not None:
            empreintes_vues[emp_proche]["nb_reprises"] += 1
            rapport.enregistrer_rejet("R11_doublon_approx", slug)
            continue

        propre["nb_reprises"] = 1
        urls_vues.add(propre["url_canonique"])
        empreintes_vues[emp] = propre
        tokens_retenus.append((emp, toks))
        articles_retenus.append(propre)

    rapport.nb_retenus = len(articles_retenus)

    with conn.transaction(), conn.cursor() as cur:
            for art in articles_retenus:
                cur.execute(
                    """
                    INSERT INTO articles_propres (
                        source_slug, titre, titre_normalise, resume, rubrique,
                        url_canonique, empreinte_titre, publie_le, collecte_le, nb_reprises
                    )
                    VALUES (
                        %(source_slug)s, %(titre)s, %(titre_normalise)s, %(resume)s, %(rubrique)s,
                        %(url_canonique)s, %(empreinte_titre)s, %(publie_le)s, %(collecte_le)s, %(nb_reprises)s
                    )
                    ON CONFLICT (empreinte_titre) DO UPDATE SET
                        nb_reprises = GREATEST(articles_propres.nb_reprises, EXCLUDED.nb_reprises),
                        nettoye_le = NOW();
                    """,
                    art,
                )

            cur.execute(
                """
                INSERT INTO rapports_qualite (
                    run_id, fenetre_debut, fenetre_fin,
                    nb_bruts_lus, nb_retenus, nb_rejetes,
                    rejets_par_regle, rejets_par_source
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (run_id) DO UPDATE SET
                    execute_le = NOW(),
                    nb_bruts_lus = EXCLUDED.nb_bruts_lus,
                    nb_retenus = EXCLUDED.nb_retenus,
                    nb_rejetes = EXCLUDED.nb_rejetes,
                    rejets_par_regle = EXCLUDED.rejets_par_regle,
                    rejets_par_source = EXCLUDED.rejets_par_source;
                """,
                (
                    rapport.run_id,
                    rapport.fenetre_debut,
                    rapport.fenetre_fin,
                    rapport.nb_bruts_lus,
                    rapport.nb_retenus,
                    rapport.nb_rejetes,
                    Jsonb(dict(rapport.rejets_par_regle)),
                    Jsonb(dict(rapport.rejets_par_source)),
                ),
            )

    return rapport


def main() -> None:
    with connexion() as conn:
        rapport = nettoyer_et_persister(conn)
    print(json.dumps(rapport.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()