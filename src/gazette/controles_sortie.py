"""Contrôles en sortie (TD 7) : une édition qui ne passe pas n'est pas publiée.

Ces contrôles portent sur l'édition construite (données) et sur la page rendue (structure).
Chacun est un fait, avec sa valeur mesurée et son seuil, tracé dans le rapport de livraison :

  fraicheur            aucun article affiché de plus de ``fraicheur_heures`` h
  themes_non_vides     chaque thème a entre ``articles_par_theme_min`` et ``_max`` articles
  liens_uniques        aucun lien affiché deux fois
  articles_suffisants  au moins ``articles_min`` articles dans la fenêtre
  sources_suffisantes  au moins ``sources_min`` sources (PQN + PQR) dans la fenêtre
  themes_suffisants    au moins ``themes_min`` thèmes dans l'édition
  heure_limite         génération terminée avant ``heure_limite`` (heure de Paris)
  page_conforme        la page respecte le schéma 1.0 (docs/donnees.md)

Les seuils vivent dans config/edition.yaml (choisis par l'équipe, voir docs/donnees.md).
Un contrôle peut être « ignoré » pour une exécution manuelle (ex. l'heure limite) ; il reste
mesuré, tracé comme ignoré, et ne l'est jamais dans l'exécution planifiée.
"""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta, tzinfo
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import yaml

from gazette.edition import SCHEMA_VERSION, Edition, fuseau_paris

CHEMIN_CONFIG_DEFAUT = Path("config/edition.yaml")
NB_CHAMPS_COUVERTURE = 5  # articles, sources, génération, version du modèle, run


@dataclass(frozen=True)
class Resultat:
    nom: str
    ok: bool
    valeur: Any
    seuil: Any
    detail: str | None = None
    ignore: bool = False  # échec non bloquant, décidé pour cette exécution manuelle


def charger_config(chemin: Path | str | None = None) -> dict[str, Any]:
    """Seuils des contrôles (config/edition.yaml, ou EDITION_CONFIG)."""
    cible = Path(chemin or os.getenv("EDITION_CONFIG") or CHEMIN_CONFIG_DEFAUT)
    with cible.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)["controles"]


def _heures(delta: timedelta) -> float:
    return round(delta.total_seconds() / 3600, 1)


# ---- Les contrôles, un par fait ----
def controle_fraicheur(edition: Edition, cfg: dict[str, Any]) -> Resultat:
    limite = timedelta(hours=cfg["fraicheur_heures"])
    genere = edition.couverture.genere_le
    ages = [(genere - a.publie_le, a) for t in edition.themes for a in t.articles]
    perimes = [(age, a) for age, a in ages if age > limite]
    plus_vieux = max((age for age, _ in ages), default=timedelta(0))
    detail = None
    if perimes:
        exemples = ", ".join(f"{a.source} ({_heures(age)} h)" for age, a in perimes[:3])
        detail = f"{len(perimes)} article(s) de plus de {cfg['fraicheur_heures']} h : {exemples}"
    return Resultat("fraicheur", not perimes, _heures(plus_vieux), cfg["fraicheur_heures"], detail)


def controle_themes_non_vides(edition: Edition, cfg: dict[str, Any]) -> Resultat:
    mini, maxi = cfg["articles_par_theme_min"], cfg["articles_par_theme_max"]
    fautifs = [
        f"thème {i} : {len(t.articles)} article(s)"
        for i, t in enumerate(edition.themes, 1)
        if not mini <= len(t.articles) <= maxi
    ]
    return Resultat(
        "themes_non_vides", not fautifs, len(fautifs), f"{mini} à {maxi} articles par thème",
        "; ".join(fautifs) or None,
    )


def controle_liens_uniques(edition: Edition, cfg: dict[str, Any]) -> Resultat:
    compte = Counter(a.lien for t in edition.themes for a in t.articles)
    doublons = [lien for lien, n in compte.items() if n > 1]
    return Resultat(
        "liens_uniques", not doublons, len(doublons), 0,
        f"lien affiché plusieurs fois : {doublons[0]}" if doublons else None,
    )


def controle_articles_suffisants(edition: Edition, cfg: dict[str, Any]) -> Resultat:
    n = edition.couverture.nb_articles
    return Resultat("articles_suffisants", n >= cfg["articles_min"], n, cfg["articles_min"])


def controle_sources_suffisantes(edition: Edition, cfg: dict[str, Any]) -> Resultat:
    n = edition.couverture.nb_sources_pqn + edition.couverture.nb_sources_pqr
    return Resultat("sources_suffisantes", n >= cfg["sources_min"], n, cfg["sources_min"])


def controle_themes_suffisants(edition: Edition, cfg: dict[str, Any]) -> Resultat:
    n = len(edition.themes)
    return Resultat("themes_suffisants", n >= cfg["themes_min"], n, cfg["themes_min"])


def controle_heure_limite(
    edition: Edition, cfg: dict[str, Any], termine_le: datetime, fuseau: tzinfo
) -> Resultat:
    heure, minute = (int(x) for x in cfg["heure_limite"].split(":"))
    limite = datetime.combine(edition.date, time(heure, minute), tzinfo=fuseau)
    fin = termine_le.astimezone(fuseau)
    detail = None
    if fin > limite:
        detail = f"terminée le {fin:%Y-%m-%d à %H:%M}, après {cfg['heure_limite']} le {edition.date}"
    return Resultat("heure_limite", fin <= limite, f"{fin:%H:%M}", cfg["heure_limite"], detail)


class _Structure(HTMLParser):
    """Relève dans la page ce que le schéma 1.0 impose, sans interpréter le contenu."""

    def __init__(self) -> None:
        super().__init__()
        self.schema: str | None = None
        self.main: dict[str, str | None] | None = None
        self.themes = 0
        self.articles = 0
        self.titres = 0
        self.champs_couverture = 0
        self._dans_pied = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "meta" and a.get("name") == "gazette-schema":
            self.schema = a.get("content")
        elif tag == "main" and "edition" in classes:
            self.main = a
        elif tag == "section" and "theme" in classes:
            self.themes += 1
        elif tag == "h2" and "theme-titre" in classes:
            self.titres += 1
        elif tag == "li" and "article" in classes:
            self.articles += 1
        elif tag == "footer" and "couverture" in classes:
            self._dans_pied = True
        elif tag == "dt" and self._dans_pied:
            self.champs_couverture += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "footer":
            self._dans_pied = False


def controle_page_conforme(edition: Edition, page: str) -> Resultat:
    structure = _Structure()
    structure.feed(page)
    problemes: list[str] = []
    if structure.schema != SCHEMA_VERSION:
        problemes.append(f"schéma {structure.schema!r} au lieu de {SCHEMA_VERSION!r}")
    if structure.main is None:
        problemes.append("balise <main class=\"edition\"> absente")
    else:
        if structure.main.get("data-date") != edition.date.isoformat():
            problemes.append("data-date différent de la date de l'édition")
        if structure.main.get("data-run-id") != edition.couverture.run_id:
            problemes.append("data-run-id différent du run")
    if structure.themes != len(edition.themes) or structure.titres != len(edition.themes):
        problemes.append(f"{structure.themes} section(s) pour {len(edition.themes)} thème(s)")
    if structure.articles != edition.nb_articles_affiches:
        problemes.append(f"{structure.articles} article(s) dans la page, attendu "
                         f"{edition.nb_articles_affiches}")
    if structure.champs_couverture != NB_CHAMPS_COUVERTURE:
        problemes.append(f"{structure.champs_couverture} champ(s) de couverture, attendu "
                         f"{NB_CHAMPS_COUVERTURE}")
    return Resultat("page_conforme", not problemes, len(problemes), 0, "; ".join(problemes) or None)


# ---- Ensemble ----
def verifier(
    edition: Edition,
    page: str,
    cfg: dict[str, Any],
    termine_le: datetime,
    ignorer: Iterable[str] = (),
    fuseau: tzinfo | None = None,
) -> list[Resultat]:
    """Tous les contrôles, dans un ordre fixe. ``ignorer`` : noms non bloquants (exécution manuelle)."""
    fuseau = fuseau or fuseau_paris()
    ignorer = set(ignorer)
    resultats = [
        controle_fraicheur(edition, cfg),
        controle_themes_non_vides(edition, cfg),
        controle_liens_uniques(edition, cfg),
        controle_articles_suffisants(edition, cfg),
        controle_sources_suffisantes(edition, cfg),
        controle_themes_suffisants(edition, cfg),
        controle_heure_limite(edition, cfg, termine_le, fuseau),
        controle_page_conforme(edition, page),
    ]
    return [
        Resultat(r.nom, r.ok, r.valeur, r.seuil, r.detail, ignore=(not r.ok and r.nom in ignorer))
        for r in resultats
    ]


def bloquants(resultats: Iterable[Resultat]) -> list[Resultat]:
    return [r for r in resultats if not r.ok and not r.ignore]


def resume(resultats: Iterable[Resultat]) -> str:
    """Un contrôle par ligne, lisible dans un terminal ou un mail."""
    lignes = []
    for r in resultats:
        etat = "OK" if r.ok else ("IGNORÉ" if r.ignore else "ÉCHEC")
        ligne = f"{etat:<7} {r.nom:<20} valeur={r.valeur}  seuil={r.seuil}"
        if r.detail:
            ligne += f"  — {r.detail}"
        lignes.append(ligne)
    return "\n".join(lignes)
