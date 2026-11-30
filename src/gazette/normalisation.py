"""Normalisation des champs du brut : une fonction pure par transformation.

Chaque fonction prend une valeur et en renvoie une nouvelle, sans effet de bord :
elles se testent une par une (tests/test_normalisation.py).
"""

from __future__ import annotations

import html
import re
import unicodedata
from datetime import datetime, timezone

EXTRAIT_MAX = 300

_BALISE = re.compile(r"<[^>]+>")
_ESPACES = re.compile(r"\s+")
# Un caractère UTF-8 relu en CP1252 devient une séquence : octet de tête (Ã, Â, â, Å…) suivi
# de 1 à 3 octets de continuation (0x80-0xBF), affichés en Latin-1 ou en CP1252 (€, ‰, ’, œ…).
# "é" -> "Ã©", "É" -> "Ã‰", "’" -> "â€™", "à" -> "Ã" + espace insécable.
_SUITE = (
    "[\u0080-¿ŒœŠšŸŽžƒˆ˜"
    "–-›€™]"
)
_MOJIBAKE = re.compile(
    f"[Â-ß]{_SUITE}|[à-ï]{_SUITE}{{2}}|[ð-ô]{_SUITE}{{3}}"
)
# Surtitre EBRA : « Justice. », « Haut-Rhin. » (un point ; « Élections : … » n'en est pas un)
_SURTITRE = re.compile(r"^[^.:!?]{2,40}?\s*\.\s+(?=\S)")
_PONCTUATION = re.compile(r"[^\w\s]")


def retirer_html(texte: str) -> str:
    """Remplace les balises HTML par un espace."""
    return _BALISE.sub(" ", texte)


def decoder_entites(texte: str) -> str:
    """&amp; -> &, &eacute; -> é, &#8217; -> ’."""
    return html.unescape(texte)


def _reparer_sequence(m: re.Match) -> str:
    sequence = m.group(0)
    for codec in ("cp1252", "latin-1"):
        try:
            return sequence.encode(codec).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return sequence  # pas de l'UTF-8 valide : ce n'était pas du mojibake, on n'y touche pas


def reparer_encodage(texte: str) -> str:
    """Répare les séquences UTF-8 relues en CP1252 ("Ã©" -> "é"), une par une : un texte
    qui mélange du sain et du cassé est réparé aussi. Un texte sain est rendu tel quel."""
    return _MOJIBAKE.sub(_reparer_sequence, texte)


# Erreur inverse : du Latin-1 lu comme de l'UTF-8. Trois octets « é », espace insécable, « » »
# (E9 A0 BB) forment un caractère chinois valide : « libert頻 » pour « liberté » ». Vu le 30/11 dans
# 7 titres EBRA.
_INVERSE = re.compile("[㐀-鿿가-힯]")


def _reparer_inverse(m: re.Match) -> str:
    caractere = m.group(0)
    try:
        latin = caractere.encode("utf-8").decode("cp1252")
    except UnicodeDecodeError:
        latin = caractere.encode("utf-8").decode("latin-1")
    # on ne remplace que si le résultat est du texte latin imprimable (accents, ponctuation)
    if all(c.isprintable() or c == " " for c in latin) and all(ord(c) < 0x2100 for c in latin):
        return latin
    return caractere


def reparer_encodage_inverse(texte: str) -> str:
    """Répare un texte Latin-1 décodé à tort en UTF-8 (« libert頻 » -> « liberté » »)."""
    return _INVERSE.sub(_reparer_inverse, texte)


def encodage_casse(texte: str) -> bool:
    """Vrai s'il reste des traces d'encodage cassé (mojibake, caractère de remplacement, ou
    caractère asiatique isolé dans un titre français)."""
    return "�" in texte or bool(_INVERSE.search(texte)) or any(
        _reparer_sequence(m) != m.group(0) for m in _MOJIBAKE.finditer(texte)
    )


def normaliser_espaces(texte: str) -> str:
    """Espaces insécables, tabulations, retours à la ligne -> un seul espace ; bords rognés."""
    return _ESPACES.sub(" ", texte.replace("\xa0", " ").replace(" ", " ")).strip()


def borner(texte: str, longueur: int = EXTRAIT_MAX) -> str:
    """Coupe à `longueur` caractères au plus, sur une fin de mot, terminé par « … »."""
    if len(texte) <= longueur:
        return texte
    coupe = texte[: longueur - 1].rsplit(" ", 1)[0].rstrip(" ,;:.")
    return coupe + "…"


def date_utc(valeur: str | None) -> str | None:
    """Date ISO 8601 -> ISO 8601 en UTC. Date sans fuseau : supposée UTC. Invalide : None."""
    if not valeur:
        return None
    try:
        d = datetime.fromisoformat(valeur.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).isoformat()


def nettoyer_texte(texte: str | None) -> str:
    """Chaîne complète pour un titre ou un extrait : HTML, entités, encodage, espaces."""
    if not texte:
        return ""
    return normaliser_espaces(
        reparer_encodage_inverse(reparer_encodage(decoder_entites(retirer_html(texte))))
    )


def cle_titre(titre: str) -> str:
    """Clé de comparaison pour le dédoublonnage : sans surtitre (« Insolite. »), sans accents,
    sans ponctuation, en minuscules. « L'OM gagne ! » et « l’OM gagne » ont la même clé."""
    sans_surtitre = _SURTITRE.sub("", titre)
    sans_accents = "".join(
        c for c in unicodedata.normalize("NFKD", sans_surtitre) if not unicodedata.combining(c)
    )
    return normaliser_espaces(_PONCTUATION.sub(" ", sans_accents.casefold()))


def normaliser_article(item: dict) -> dict:
    """Applique toutes les transformations à une ligne du brut. Ne modifie pas l'entrée."""
    titre = nettoyer_texte(item.get("titre"))
    return {
        **item,
        "titre": titre,
        "resume": borner(nettoyer_texte(item.get("resume"))),
        "rubrique": nettoyer_texte(item.get("rubrique")) or None,
        "publie_le": date_utc(item.get("publie_le")),
        "cle_titre": cle_titre(titre),
    }
