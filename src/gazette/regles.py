"""Règles d'exclusion : lisibles (regex, listes, seuils), identifiées, documentées dans
docs/qualite.md. Pas de modèle : le regroupement sémantique, c'est le TD 5.

Une règle prend un article normalisé et renvoie un détail (pourquoi) ou None.
Les règles sont appliquées dans l'ordre de REGLES : la première qui répond l'emporte,
un article rejeté porte donc une seule règle (le rapport compte par règle).
Les doublons (R09, R10) ont besoin du contexte du passage : voir `trier`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from gazette.normalisation import encodage_casse

# ---- Configuration (à ajuster après lecture des rapports : noter le changement dans
# docs/qualite.md) ----

# R01 : contenu commercial
PUBLI = re.compile(
    r"publi[- ]?(reportage|r[ée]dactionnel|information)|contenus? (sponsoris|partenaire)"
    r"|en partenariat avec|brand ?content|code promo|bons? plans?\b|notre s[ée]lection"
    r"|/(partenaires?|publi-?reportage|contenus?-partenaires?|bons-plans)/",
    re.IGNORECASE,
)
# R02 : horoscope, programmes et actualité télé
HOROSCOPE_TV = re.compile(
    r"horoscope|astrolog|\bprogramme t[ée]l[ée]\b|programme tv|ce soir à la t[ée]l[ée]"
    r"|que regarder ce soir|tvmag\.|/programme-tv/|/horoscope",
    re.IGNORECASE,
)
# R03 : jeux et concours (préfixe de titre ou chemin du lien : « remporte le concours » est
# une information, on ne regarde donc pas le mot seul)
JEUX = re.compile(
    r"^(quiz|jeu[- ]concours|grand jeu|concours|mots[- ]crois[ée]s|sudoku|testez[- ]vous)\b"
    r"|/(jeux-concours|jeu-concours|quiz|mots-croises|sudoku)/",
    re.IGNORECASE,
)
# R04 : formats non textuels (le titre annonce un son ou une galerie)
FORMAT = re.compile(r"^(podcast|photos|diaporama|en images)\s*[.:\-–]", re.IGNORECASE)
# R05 : rubriques hors périmètre d'une gazette d'actualité (comparaison sans casse)
RUBRIQUES_EXCLUES = {"people", "insolite", "horoscope", "jeux", "'o2 week-end", "actu télé"}
SURTITRES_EXCLUS = re.compile(r"^(insolite|people)\s*[.:]", re.IGNORECASE)
# R06 : variable de gabarit du CMS restée dans le titre (vu le 30/11 : Le Républicain Lorrain,
# « Vidéo. $content.TitleNoTags »). Syntaxe compatible avec les regex PostgreSQL (contrôle).
GABARIT = re.compile(r"\$content\.|\$\{|\{\{|\}\}|%[A-Z_]{3,}%")
# R07 : tolérance sur les horloges des éditeurs
TOLERANCE_FUTUR = timedelta(minutes=5)
# R10 : deux titres sont « les mêmes à deux mots près » au-delà de ce seuil
SEUIL_JACCARD = 0.8
MOTS_MIN_JACCARD = 4  # en dessous, deux titres courts se ressemblent trop facilement


@dataclass(frozen=True)
class Regle:
    id: str
    ecarte: str
    verifier: Callable[[dict, datetime], str | None]


def _texte(a: dict) -> str:
    return f"{a['titre']} {a.get('lien') or ''}"


def r01_publi(a: dict, _: datetime) -> str | None:
    m = PUBLI.search(_texte(a)) or PUBLI.search(a.get("rubrique") or "")
    return f"contenu commercial : « {m.group(0)} »" if m else None


def r02_horoscope_tv(a: dict, _: datetime) -> str | None:
    m = HOROSCOPE_TV.search(_texte(a))
    return f"horoscope / télé : « {m.group(0)} »" if m else None


def r03_jeux(a: dict, _: datetime) -> str | None:
    m = JEUX.search(a["titre"]) or JEUX.search(a.get("lien") or "")
    return f"jeu / concours : « {m.group(0).strip()} »" if m else None


def r04_format(a: dict, _: datetime) -> str | None:
    m = FORMAT.search(a["titre"])
    return f"format non textuel : « {m.group(1)} »" if m else None


def r05_rubrique(a: dict, _: datetime) -> str | None:
    rubrique = (a.get("rubrique") or "").casefold()
    if rubrique in RUBRIQUES_EXCLUES:
        return f"rubrique exclue : « {a['rubrique']} »"
    m = SURTITRES_EXCLUS.search(a["titre"])
    return f"surtitre exclu : « {m.group(1)} »" if m else None


def r06_titre_vide(a: dict, _: datetime) -> str | None:
    if not a["titre"]:
        return "titre vide"
    m = GABARIT.search(a["titre"])
    return f"titre non rempli (gabarit « {m.group(0)} »)" if m else None


def r07_date_future(a: dict, maintenant: datetime) -> str | None:
    if not a.get("publie_le"):
        return "date absente ou illisible"
    if datetime.fromisoformat(a["publie_le"]) > maintenant + TOLERANCE_FUTUR:
        return f"date future : {a['publie_le']}"
    return None


def r08_encodage(a: dict, _: datetime) -> str | None:
    return "encodage cassé après réparation" if encodage_casse(_texte(a)) else None


# Ordre d'application : d'abord les champs inutilisables, puis le contenu.
REGLES: list[Regle] = [
    Regle("R06_titre_vide", "titre vide ou gabarit non rempli", r06_titre_vide),
    Regle("R07_date_future", "date dans le futur ou absente", r07_date_future),
    Regle("R08_encodage", "encodage encore cassé", r08_encodage),
    Regle("R01_publi", "publi-reportages, contenus partenaires, bons plans", r01_publi),
    Regle("R02_horoscope_tv", "horoscope, programmes et actu télé", r02_horoscope_tv),
    Regle("R03_jeux", "quiz, jeux, concours", r03_jeux),
    Regle("R04_format", "podcasts, galeries photos", r04_format),
    Regle("R05_rubrique", "rubriques People, Insolite…", r05_rubrique),
]
R09 = "R09_doublon_exact"
R10 = "R10_doublon_approx"
IDS = [r.id for r in REGLES] + [R09, R10]


def mots(cle: str) -> frozenset[str]:
    return frozenset(cle.split())


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """|A ∩ B| / |A ∪ B| : 1 pour deux ensembles identiques, 0 sans mot commun."""
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def premiere_regle(article: dict, maintenant: datetime) -> tuple[str, str] | None:
    """(id, détail) de la première règle qui écarte l'article, sinon None."""
    for regle in REGLES:
        detail = regle.verifier(article, maintenant)
        if detail:
            return regle.id, detail
    return None


def trier(
    articles: list[dict],
    cles_existantes: dict[str, str] | None = None,
    maintenant: datetime | None = None,
) -> tuple[list[dict], list[dict]]:
    """Sépare les articles normalisés en (gardés, rejetés). Fonction pure.

    `cles_existantes` : {cle_titre: source} des articles déjà propres (passages précédents),
    pour qu'une reprise arrivée plus tard soit aussi reconnue comme doublon.
    Les articles sont traités du plus ancien au plus récent : l'original est gardé,
    les reprises sont rejetées. Chaque rejeté reçoit `regle` et `detail` ; une reprise (R09, R10)
    reçoit aussi `original`, la clé de titre de l'article gardé (sinon `None`).
    """
    maintenant = maintenant or datetime.now(timezone.utc)
    vus: dict[str, str] = dict(cles_existantes or {})
    vus_mots = [(mots(c), c) for c in vus if len(mots(c)) >= MOTS_MIN_JACCARD]
    gardes, rejetes = [], []

    for a in sorted(articles, key=lambda x: (x.get("publie_le") or "", x.get("id") or "")):
        motif = premiere_regle(a, maintenant)
        cle = a["cle_titre"]
        original = None  # cle_titre de l'article gardé dont celui-ci est la reprise
        if not motif and cle in vus:
            motif = (R09, f"même titre que {vus[cle]}")
            original = cle
        if not motif and len(mots(cle)) >= MOTS_MIN_JACCARD:
            m = mots(cle)
            proche = max(vus_mots, key=lambda v: jaccard(m, v[0]), default=None)
            if proche and (score := jaccard(m, proche[0])) >= SEUIL_JACCARD:
                motif = (R10, f"Jaccard {score:.2f} avec un titre de {vus[proche[1]]}")
                original = proche[1]
        if motif:
            rejetes.append({**a, "regle": motif[0], "detail": motif[1], "original": original})
            continue
        gardes.append(a)
        vus[cle] = a["source"]
        if len(mots(cle)) >= MOTS_MIN_JACCARD:
            vus_mots.append((mots(cle), cle))
    return gardes, rejetes
