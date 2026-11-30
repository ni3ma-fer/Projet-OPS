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

from gazette.normalisation import cle_titre, encodage_casse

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
# Ajusté le 30/11 : seuls les podcasts. « Photos. », « En images » et « Diaporama » portent de vrais
# sujets (« Photos. Le barrage du Châtelot déborde ») : 7 articles sur 9 étaient de vraies infos.
FORMAT = re.compile(r"^(podcast)\s*[.:\-–]", re.IGNORECASE)
# R05 : rubriques hors périmètre d'une gazette d'actualité (comparaison sans casse)
# Ajusté le 30/11 : « Insolite » retirée des rubriques. EBRA et Midi Libre y classent de vrais faits
# divers (« Son corps momifié découvert… », « Serpent perdu à Pontarlier »). Le buzz porte, lui, le
# surtitre « Insolite. » (« Insolite. La tarte de la dépression… ») : c'est le surtitre qui décide.
RUBRIQUES_EXCLUES = {"people", "horoscope", "jeux", "'o2 week-end", "actu télé"}
SURTITRES_EXCLUS = re.compile(r"^(insolite|people)\s*[.:]", re.IGNORECASE)
# R06 : variable de gabarit du CMS restée dans le titre (vu le 30/11 : Le Républicain Lorrain,
# « Vidéo. $content.TitleNoTags »). Syntaxe compatible avec les regex PostgreSQL (contrôle).
GABARIT = re.compile(r"\$content\.|\$\{|\{\{|\}\}|%[A-Z_]{3,}%")
# R07 : tolérance sur les horloges des éditeurs
TOLERANCE_FUTUR = timedelta(minutes=5)
# R10 : deux titres sont « les mêmes à deux mots près » au-delà de ce seuil
SEUIL_JACCARD = 0.8
MOTS_MIN_JACCARD = 4  # en dessous, deux titres courts se ressemblent trop facilement
# R09 et R10 (ajustés le 30/11) : des titres identiques ou proches ne suffisent pas, l'extrait
# doit lui aussi se ressembler. Mesuré sur 33 paires de titres proches : extraits à 0,35 au plus (rédactions
# distinctes) ou à 1,0 (même article repris), rien entre les deux. Extrait trop court ou absent :
# on retombe sur le titre seul, comme avant.
SEUIL_EXTRAIT = 0.6
MOTS_MIN_EXTRAIT = 5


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
    Regle("R04_format", "podcasts", r04_format),
    Regle("R05_rubrique", "rubriques People, lifestyle, actu télé ; surtitre Insolite.", r05_rubrique),
]
R09 = "R09_doublon_exact"
R10 = "R10_doublon_approx"
IDS = [r.id for r in REGLES] + [R09, R10]
DOUBLONS = frozenset({R09, R10})

# Poids d'une règle sur une source : rapport du matin, contrôle (alerte par mail), évaluation.
# Au-delà, on va lire les articles bloqués avant de toucher au code.
SEUIL_POIDS_SOURCE = 0.3
MIN_ENTREES_SOURCE = 10  # sur une source plus petite, un pourcentage ne veut rien dire


def regles_lourdes(par_source: dict, seuil: float = SEUIL_POIDS_SOURCE,
                   minimum: int = MIN_ENTREES_SOURCE) -> list[dict]:
    """Règles qui retirent plus de `seuil` des entrées d'une source (au moins `minimum` entrées).

    `par_source` : {source: {"gardes": n, "rejetes": n, "regles": {règle: n}}}. Fonction pure.
    Un doublon (R09, R10) est marqué : entre titres d'un même groupe de presse, c'est attendu.
    """
    lourdes = []
    for source, s in par_source.items():
        entres = s["gardes"] + s["rejetes"]
        if entres < minimum:
            continue
        for regle, n in s["regles"].items():
            if n / entres > seuil:
                lourdes.append({"regle": regle, "source": source, "rejets": n, "entres": entres,
                                "part": n / entres, "doublon": regle in DOUBLONS})
    return sorted(lourdes, key=lambda x: (-x["part"], x["regle"], x["source"]))


def part_max_hors_doublons(par_source: dict, minimum: int = MIN_ENTREES_SOURCE) -> dict | None:
    """La règle de contenu (hors doublons) qui pèse le plus sur une source, même sous le seuil."""
    toutes = regles_lourdes(par_source, seuil=0.0, minimum=minimum)
    return next((x for x in toutes if not x["doublon"]), None)


def mots(cle: str) -> frozenset[str]:
    return frozenset(cle.split())


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """|A ∩ B| / |A ∪ B| : 1 pour deux ensembles identiques, 0 sans mot commun."""
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def similitude_extrait(a: frozenset[str], b: frozenset[str]) -> float | None:
    """Jaccard des extraits, ou None si l'un des deux est trop court pour comparer."""
    if len(a) < MOTS_MIN_EXTRAIT or len(b) < MOTS_MIN_EXTRAIT:
        return None
    return jaccard(a, b)


def mots_extrait(article: dict) -> frozenset[str]:
    return mots(cle_titre(article.get("resume") or ""))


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
    extraits_existants: dict[str, str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Sépare les articles normalisés en (gardés, rejetés). Fonction pure.

    `cles_existantes` : {cle_titre: source} des articles déjà propres (passages précédents),
    pour qu'une reprise arrivée plus tard soit aussi reconnue comme doublon.
    `extraits_existants` : {cle_titre: extrait} des mêmes articles, pour que R09 et R10 comparent
    aussi l'extrait (absent : on retombe sur le titre seul).
    Les articles sont traités du plus ancien au plus récent : l'original est gardé,
    les reprises sont rejetées. Chaque rejeté reçoit `regle` et `detail` ; une reprise (R09, R10)
    reçoit aussi `original`, la clé de titre de l'article gardé (sinon `None`).
    """
    maintenant = maintenant or datetime.now(timezone.utc)
    vus: dict[str, str] = dict(cles_existantes or {})
    extraits = extraits_existants or {}
    # (mots du titre, clé de titre, mots de l'extrait) des originaux déjà gardés
    vus_mots = [
        (mots(c), c, mots(cle_titre(extraits.get(c, ""))))
        for c in vus if len(mots(c)) >= MOTS_MIN_JACCARD
    ]
    # extraits des originaux gardés, par clé de titre : deux articles de même titre mais d'extraits
    # différents (rédactions distinctes) ne sont pas un doublon
    extraits_vus: dict[str, list[frozenset[str]]] = {
        c: [mots(cle_titre(extraits.get(c, "")))] for c in vus
    }
    gardes, rejetes = [], []

    for a in sorted(articles, key=lambda x: (x.get("publie_le") or "", x.get("id") or "")):
        motif = premiere_regle(a, maintenant)
        cle = a["cle_titre"]
        original = None  # cle_titre de l'article gardé dont celui-ci est la reprise
        if not motif and cle in vus:
            me = mots_extrait(a)
            sims = [similitude_extrait(me, e) for e in extraits_vus.get(cle, [])]
            if not sims or any(x is None or x >= SEUIL_EXTRAIT for x in sims):
                motif = (R09, f"même titre que {vus[cle]}")
                original = cle
        if not motif and len(mots(cle)) >= MOTS_MIN_JACCARD:
            m, me = mots(cle), mots_extrait(a)
            proches = sorted(
                ((jaccard(m, v[0]), v) for v in vus_mots), key=lambda x: x[0], reverse=True
            )
            for score, v in proches:
                if score < SEUIL_JACCARD:
                    break
                sim = similitude_extrait(me, v[2])
                if sim is not None and sim < SEUIL_EXTRAIT:
                    continue  # titre proche mais extrait différent : rédaction distincte
                detail = f"Jaccard {score:.2f} avec un titre de {vus[v[1]]}"
                if sim is not None:
                    detail += f", extrait {sim:.2f}"
                motif = (R10, detail)
                original = v[1]
                break
        if motif:
            rejetes.append({**a, "regle": motif[0], "detail": motif[1], "original": original})
            continue
        gardes.append(a)
        vus[cle] = a["source"]
        extraits_vus.setdefault(cle, []).append(mots_extrait(a))
        if len(mots(cle)) >= MOTS_MIN_JACCARD:
            vus_mots.append((mots(cle), cle, mots_extrait(a)))
    return gardes, rejetes
