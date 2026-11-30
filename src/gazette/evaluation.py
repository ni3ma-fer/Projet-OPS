"""Évaluation des règles d'exclusion : leur POIDS (combien, sur qui) et leur PRÉCISION
(ont-elles raison ?), pour repérer une règle trop bloquante avant de la modifier.

    python -m gazette.evaluation echantillon     # tire des articles à annoter
    (remplir la colonne `pollution` de evaluation/annotations.csv : oui / non)
    python -m gazette.evaluation rapport         # poids + précision + diagnostic par règle

Méthode
- Le poids se mesure sur tout le brut disponible (48 h), sans annotation, de trois façons :
  * `seule`     : articles que la règle écarterait si elle était seule (indépendant de l'ordre) ;
  * `effective` : articles qu'elle écarte vraiment (première règle qui répond, comme `trier`) ;
  * `exclusive` : articles qu'AUCUNE autre règle de contenu n'écarte : ce qu'on perdrait sans elle.
- La précision demande un jugement humain. On annote l'ARTICLE (« est-ce de la pollution ? »),
  pas la décision : les annotations restent valables quand une règle change, et la précision
  de la nouvelle version se recalcule aussitôt. Intervalle de Wilson à 95 % : sur 10 annotations,
  la précision est incertaine et le rapport le dit.
- Les articles gardés sont aussi échantillonnés : un gardé annoté « oui » est une fuite (une
  pollution qu'aucune règle n'attrape), piste pour une nouvelle règle.
"""

from __future__ import annotations

import argparse
import csv
import math
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from gazette.normalisation import normaliser_article
from gazette.regles import (
    IDS,
    MIN_ENTREES_SOURCE,
    R09,
    R10,
    REGLES,
    SEUIL_POIDS_SOURCE,
    trier,
)

ANNOTATIONS = Path("evaluation/annotations.csv")
COLONNES = ["id", "tire_le", "source", "publie_le", "rubrique", "titre", "lien",
            "decision", "pollution", "commentaire"]
GARDE = "GARDE"

# Seuils du diagnostic (à discuter en équipe, comme les règles)
MIN_ANNOTATIONS = 10        # en dessous, la précision n'est pas mesurée
PRECISION_MIN = 0.9         # précision observée en dessous : trop de faux positifs
POIDS_SOURCE_MAX = SEUIL_POIDS_SOURCE  # une règle qui retire plus de 30 % d'une source pèse lourd


# ---- Statistique ----
def wilson(succes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalle de confiance à 95 % d'une proportion (Wilson) : honnête même sur petit n."""
    if total == 0:
        return 0.0, 1.0
    p = succes / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    marge = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return max(0.0, centre - marge), min(1.0, centre + marge)


# ---- Poids (pur) ----
def declenchements(article: dict, maintenant: datetime) -> list[str]:
    """Toutes les règles de contenu qui répondent sur l'article, pas seulement la première."""
    return [r.id for r in REGLES if r.verifier(article, maintenant)]


def mesurer_poids(articles: list[dict], maintenant: datetime) -> dict:
    """Poids de chaque règle sur un corpus d'articles normalisés."""
    gardes, rejetes = trier(articles, maintenant=maintenant)
    effective = Counter(a["regle"] for a in rejetes)
    seule, exclusive = Counter(), Counter()
    chevauchements: Counter = Counter()
    for a in articles:
        ids = declenchements(a, maintenant)
        seule.update(ids)
        if len(ids) == 1:
            exclusive[ids[0]] += 1
        for i, x in enumerate(ids):
            for y in ids[i + 1:]:
                chevauchements[(x, y)] += 1
    for doublon in (R09, R10):  # dépendent du contexte : seule = exclusive = effective
        seule[doublon] = exclusive[doublon] = effective[doublon]

    entrees_source = Counter(a["source"] for a in articles)
    par_regle_source: dict[str, Counter] = defaultdict(Counter)
    for a in rejetes:
        par_regle_source[a["regle"]][a["source"]] += 1

    regles = {}
    for rid in IDS:
        sources = par_regle_source[rid]
        lourdes = {
            s: n / entrees_source[s] for s, n in sources.items()
            if entrees_source[s] >= MIN_ENTREES_SOURCE and n / entrees_source[s] > POIDS_SOURCE_MAX
        }
        top = sources.most_common(1)
        regles[rid] = {
            "seule": seule[rid], "effective": effective[rid], "exclusive": exclusive[rid],
            "part_entrees": effective[rid] / len(articles) if articles else 0.0,
            "source_principale": top[0][0] if top else None,
            "part_source_principale": top[0][1] / effective[rid] if top else 0.0,
            "sources_lourdes": lourdes,
            "exemples": [a["titre"] for a in rejetes if a["regle"] == rid][:3],
        }
    return {
        "entrees": len(articles), "gardes": len(gardes), "rejetes": len(rejetes),
        "regles": regles, "chevauchements": dict(chevauchements),
    }


# ---- Précision (pur) ----
def decision_actuelle(
    annotation: dict, maintenant: datetime, doublons_actuels: dict[str, str | None] | None = None,
) -> list[str]:
    """Règles qui écarteraient aujourd'hui l'article annoté (code actuel des règles).

    Les doublons dépendent du contexte (les autres articles) : si l'article est encore dans le
    corpus, `doublons_actuels` donne la décision du code actuel ({id: R09, R10 ou None}) ;
    sinon (brut purgé), on garde la décision enregistrée au tirage."""
    article = normaliser_article({
        "titre": annotation["titre"], "resume": "", "lien": annotation["lien"],
        "rubrique": annotation["rubrique"] or None, "publie_le": annotation["publie_le"],
    })
    ids = declenchements(article, maintenant)
    if doublons_actuels is not None and annotation["id"] in doublons_actuels:
        doublon = doublons_actuels[annotation["id"]]
    else:
        doublon = annotation["decision"] if annotation["decision"] in (R09, R10) else None
    if doublon:
        ids.append(doublon)
    return ids


def doublons_du_corpus(articles: list[dict], maintenant: datetime) -> dict[str, str | None]:
    """{id: R09 / R10 / None} selon le code actuel : rejugé dans le contexte du corpus."""
    gardes, rejetes = trier(articles, maintenant=maintenant)
    decisions: dict[str, str | None] = {a["id"]: None for a in gardes}
    decisions.update({a["id"]: a["regle"] if a["regle"] in (R09, R10) else None for a in rejetes})
    return decisions


def mesurer_precision(
    annotations: list[dict], maintenant: datetime,
    doublons_actuels: dict[str, str | None] | None = None,
) -> dict:
    """Précision de chaque règle et fuites, sur les articles annotés oui / non."""
    juges = [a for a in annotations if a["pollution"].strip().lower() in ("oui", "non")]
    par_regle: dict[str, dict] = {rid: {"vrais": 0, "faux": 0, "faux_exemples": []} for rid in IDS}
    fuites, pollutions = [], 0
    for a in juges:
        pollution = a["pollution"].strip().lower() == "oui"
        pollutions += pollution
        ids = decision_actuelle(a, maintenant, doublons_actuels)
        for rid in ids:
            if pollution:
                par_regle[rid]["vrais"] += 1
            else:
                par_regle[rid]["faux"] += 1
                par_regle[rid]["faux_exemples"].append(a["titre"])
        if pollution and not ids:
            fuites.append(a)
    for p in par_regle.values():
        n = p["vrais"] + p["faux"]
        p["annotes"] = n
        p["precision"] = p["vrais"] / n if n else None
        p["intervalle"] = wilson(p["vrais"], n)
    attrapees = pollutions - len(fuites)
    return {
        "annotes": len(juges), "a_annoter": len(annotations) - len(juges),
        "regles": par_regle, "pollutions": pollutions, "fuites": fuites,
        "couverture": attrapees / pollutions if pollutions else None,
        "couverture_intervalle": wilson(attrapees, pollutions),
    }


def diagnostiquer(poids: dict, precision: dict | None) -> str:
    """Verdict lisible pour une règle : ce qu'il faut faire avant de la modifier."""
    alertes = []
    if poids["seule"] == 0:
        alertes.append("inactive sur ce corpus (garde-fou ou règle morte)")
    elif poids["exclusive"] == 0 and poids["effective"] == 0:
        alertes.append("redondante : toujours couverte par une règle placée avant")
    if poids["sources_lourdes"]:
        lourdes = ", ".join(f"{s} {t:.0%}" for s, t in poids["sources_lourdes"].items())
        alertes.append(f"pèse lourd sur {lourdes}")
    haut = (precision or {}).get("intervalle", (0.0, 1.0))[1]
    if precision and precision["annotes"] and haut < PRECISION_MIN:
        # même avec peu d'annotations, l'intervalle entier est sous le seuil : c'est certain
        alertes.append(
            f"TROP BLOQUANTE : précision {precision['precision']:.0%}, au mieux {haut:.0%} "
            f"({precision['faux']} faux positif(s) sur {precision['annotes']})"
        )
    elif precision is None or precision["annotes"] < MIN_ANNOTATIONS:
        n = 0 if precision is None else precision["annotes"]
        if poids["seule"]:
            alertes.append(f"précision inconnue ({n} annotation(s), il en faut {MIN_ANNOTATIONS})")
    elif precision["precision"] < PRECISION_MIN:
        alertes.append(
            f"TROP BLOQUANTE : précision {precision['precision']:.0%} "
            f"({precision['faux']} faux positif(s) sur {precision['annotes']})"
        )
    return " ; ".join(alertes) if alertes else "OK"


# ---- Rapport (pur) ----
def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x:.0%}"


def rendre_rapport(poids: dict, precision: dict, jour: str) -> str:
    lignes = [
        f"# Évaluation des règles du {jour}",
        "",
        (f"Corpus : {poids['entrees']} articles du brut ({poids['gardes']} gardés, "
        f"{poids['rejetes']} rejetés). Annotations : {precision['annotes']} jugées, "
        f"{precision['a_annoter']} à faire (`{ANNOTATIONS.as_posix()}`)."),
        "",
        ("- **seule** : écartés si la règle était seule ; **effective** : écartés par elle (1re règle qui"
        " répond) ; **exclusive** : écartés par elle et par aucune autre règle de contenu, soit ce qu'on"
        " perd en la supprimant."),
        ("- **précision** : part des articles écartés par la règle que l'humain juge être de la pollution"
        " (intervalle de Wilson à 95 %)."),
        "",
        "## Poids et précision par règle",
        "",
        ("| Règle | Seule | Effective | Exclusive | % des entrées | Source principale | Annotés |"
        " Précision | IC 95 % | Diagnostic |"),
        "|---|---:|---:|---:|---:|---|---:|---:|---|---|",
    ]
    for rid in IDS:
        w, p = poids["regles"][rid], precision["regles"][rid]
        principale = (f"{w['source_principale']} ({w['part_source_principale']:.0%})"
                      if w["source_principale"] else "-")
        ic = f"{p['intervalle'][0]:.0%}–{p['intervalle'][1]:.0%}" if p["annotes"] else "-"
        lignes.append(
            f"| `{rid}` | {w['seule']} | {w['effective']} | {w['exclusive']} | "
            f"{_pct(w['part_entrees'])} | {principale} | {p['annotes']} | {_pct(p['precision'])} | "
            f"{ic} | {diagnostiquer(w, p)} |"
        )
    faux = [(rid, t) for rid in IDS for t in precision["regles"][rid]["faux_exemples"]]
    lignes += ["", "## Faux positifs annotés (ce que la règle écarte à tort)", ""]
    lignes += [f"- `{rid}` : {t}" for rid, t in faux] or ["Aucun pour l'instant."]
    lignes += ["", "## Fuites (pollution qu'aucune règle n'attrape)", ""]
    if precision["couverture"] is not None:
        bas, haut = precision["couverture_intervalle"]
        lignes.append(f"Couverture : {_pct(precision['couverture'])} des pollutions annotées sont"
                      f" écartées (IC 95 % {bas:.0%}–{haut:.0%}).")
        lignes.append("")
    lignes += [f"- {a['source']} : {a['titre']} ({a['lien']})" for a in precision["fuites"]] or [
        "Aucune pour l'instant."]
    lignes += ["", "## Chevauchements (deux règles sur le même article)", ""]
    chev = sorted(poids["chevauchements"].items(), key=lambda kv: -kv[1])
    lignes += [f"- `{x}` et `{y}` : {n}" for (x, y), n in chev] or ["Aucun."]
    lignes += ["", "## Exemples écartés par règle", ""]
    for rid in IDS:
        for t in poids["regles"][rid]["exemples"]:
            lignes.append(f"- `{rid}` : {t}")
    return "\n".join(lignes) + "\n"


# ---- Échantillonnage et fichiers ----
def lire_annotations(chemin: Path = ANNOTATIONS) -> list[dict]:
    if not chemin.exists():
        return []
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def ecrire_annotations(lignes: list[dict], chemin: Path = ANNOTATIONS) -> None:
    """CSV « ; » en UTF-8 avec BOM : s'ouvre correctement dans Excel et dans VS Code."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        ecrivain = csv.DictWriter(f, fieldnames=COLONNES, delimiter=";")
        ecrivain.writeheader()
        ecrivain.writerows({c: ligne.get(c, "") for c in COLONNES} for ligne in lignes)


def echantillonner(
    articles: list[dict], deja: set[str], par_regle: int, gardes_n: int,
    maintenant: datetime, graine: int = 42,
) -> list[dict]:
    """Échantillon stratifié : jusqu'à `par_regle` rejets par règle et `gardes_n` gardés,
    tirés au hasard (graine fixe = reproductible), sans reprendre un article déjà annoté."""
    hasard = random.Random(graine)
    gardes, rejetes = trier(articles, maintenant=maintenant)
    groupes: dict[str, list[dict]] = defaultdict(list)
    for a in rejetes:
        groupes[a["regle"]].append(a)
    groupes[GARDE] = gardes
    tirage = []
    for decision in [*IDS, GARDE]:
        candidats = [a for a in groupes[decision] if a["id"] not in deja]
        n = gardes_n if decision == GARDE else par_regle
        for a in hasard.sample(candidats, min(n, len(candidats))):
            tirage.append({
                "id": a["id"], "tire_le": maintenant.date().isoformat(), "source": a["source"],
                "publie_le": a["publie_le"], "rubrique": a.get("rubrique") or "",
                "titre": a["titre"], "lien": a["lien"], "decision": decision,
                "pollution": "", "commentaire": "",
            })
    return tirage


def charger_corpus() -> list[dict]:
    from gazette.qualite import lire_brut
    from gazette.stockage import racine_brut

    return [normaliser_article(i) for i in lire_brut(racine_brut())]


def main() -> None:
    parser = argparse.ArgumentParser(description="Poids et précision des règles d'exclusion")
    sous = parser.add_subparsers(dest="commande", required=True)
    e = sous.add_parser("echantillon", help="ajoute des articles à annoter dans le CSV")
    e.add_argument("--par-regle", type=int, default=15)
    e.add_argument("--gardes", type=int, default=40)
    e.add_argument("--graine", type=int, default=42)
    sous.add_parser("rapport", help="écrit le rapport d'évaluation des règles")
    args = parser.parse_args()

    maintenant = datetime.now(timezone.utc)
    annotations = lire_annotations()
    corpus = charger_corpus()
    if args.commande == "echantillon":
        nouveaux = echantillonner(corpus, {a["id"] for a in annotations}, args.par_regle,
                                  args.gardes, maintenant, args.graine)
        ecrire_annotations(annotations + nouveaux)
        par = Counter(n["decision"] for n in nouveaux)
        print(f"{len(nouveaux)} article(s) ajoutés à {ANNOTATIONS} : "
              + ", ".join(f"{k} {v}" for k, v in par.items()))
        print("Remplir la colonne `pollution` (oui / non), puis : python -m gazette.evaluation rapport")
        return

    from gazette.qualite import dossier_rapports

    texte = rendre_rapport(mesurer_poids(corpus, maintenant), mesurer_precision(annotations, maintenant,
                                              doublons_du_corpus(corpus, maintenant)),
                           maintenant.date().isoformat())
    chemin = dossier_rapports() / f"regles-{maintenant.date().isoformat()}.md"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    print(f"rapport : {chemin}")


if __name__ == "__main__":
    main()
