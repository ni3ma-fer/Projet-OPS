"""Afficher les actualités du jour : dans le terminal, ou en page HTML « La une ».

    python -m gazette.actualites                       # la liste, lisible dans le terminal
    python -m gazette.actualites --articles 3          # avec les 3 premiers articles de chacune
    python -m gazette.actualites --html data/une.html  # la page « La une du jour »
    python -m gazette.actualites --run RUN_ID          # un run publié précis
"""

from __future__ import annotations

import argparse
import html
import sys
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


def lire_actualites(conn: Any, run_id: str | None = None) -> dict[str, Any]:
    """Le run publié (le dernier par défaut), ses actualités et leurs articles."""
    with conn.cursor() as cur:
        if run_id is None:
            cur.execute("SELECT run_id FROM themes ORDER BY id DESC LIMIT 1")
            ligne = cur.fetchone()
            if ligne is None:
                raise LookupError("aucune actualité publiée")
            run_id = ligne[0]
        cur.execute(
            "SELECT execute_le, version_modele, nb_articles FROM runs_clustering WHERE run_id = %s",
            (run_id,),
        )
        execute_le, version, nb_articles = cur.fetchone()
        cur.execute(
            """
            SELECT id, topic_num, nom, nb_sources, taille, mots_cles, cohesion, confiance,
                   premiere_vue, taille_precedente
            FROM themes WHERE run_id = %s ORDER BY topic_num
            """,
            (run_id,),
        )
        themes = cur.fetchall()
        cur.execute(
            """
            SELECT at.theme_id, a.titre, a.source, a.lien, a.publie_le, at.probabilite
            FROM articles_themes at JOIN articles_propres a ON a.id = at.article_id
            WHERE at.run_id = %s
            ORDER BY at.theme_id, at.probabilite DESC, a.publie_le DESC
            """,
            (run_id,),
        )
        articles_de: dict[int, list[dict[str, Any]]] = {}
        for theme_id, titre, source, lien, publie_le, proba in cur.fetchall():
            articles_de.setdefault(theme_id, []).append(
                {"titre": titre, "source": source, "lien": lien, "publie_le": publie_le,
                 "proximite": proba}
            )
    actualites = []
    for (tid, rang, nom, nb_sources, taille, mots, cohesion, confiance, premiere_vue,
         taille_prec) in themes:
        arts = articles_de.get(tid, [])
        dates = [a["publie_le"] for a in arts]
        actualites.append({
            "rang": rang, "titre": nom, "nb_sources": nb_sources, "nb_articles": taille,
            "mots_cles": mots or [], "cohesion": cohesion, "confiance": confiance,
            "suivi": libelle_suivi(premiere_vue, execute_le),
            "evolution": (taille - taille_prec) if taille_prec is not None else None,
            "sources": sorted({a["source"] for a in arts}),
            "articles": arts,
            "debut": min(dates) if dates else None, "fin": max(dates) if dates else None,
        })
    return {"run_id": run_id, "execute_le": execute_le, "version": version,
            "nb_articles": nb_articles, "actualites": actualites}


def libelle_suivi(premiere_vue: datetime | None, maintenant: datetime) -> str | None:
    """« nouvelle » (moins d'1 h), « depuis 5 h », « 2e jour »."""
    if premiere_vue is None:
        return None
    ecart = maintenant - premiere_vue
    heures = int(ecart.total_seconds() // 3600)
    if heures < 1:
        return "nouvelle"
    if heures < 24:
        return f"depuis {heures} h"
    return f"{ecart.days + 1}e jour"


def _heure(d: datetime | None) -> str:
    return d.astimezone(PARIS).strftime("%d/%m %H:%M") if d else "?"


def texte_terminal(une: dict[str, Any], nb_articles: int = 0, largeur: int = 100) -> str:
    lignes = [
        (f"LES ACTUALITÉS DU JOUR — {_heure(une['execute_le'])} (Paris) · version "
        f"{une['version']} · {len(une['actualites'])} actualités sur {une['nb_articles']} articles"),
        "",
    ]
    for a in une["actualites"]:
        etiquettes = [f"{a['nb_sources']} sources", f"{a['nb_articles']} articles"]
        if a["confiance"]:
            etiquettes.append(f"confiance {a['confiance']}")
        if a["suivi"]:
            etiquettes.append(a["suivi"])
        if a["evolution"]:
            etiquettes.append(f"{a['evolution']:+d} articles")
        titre = textwrap.wrap(a["titre"], largeur - 5) or [""]
        lignes.append(f"{a['rang']:>2}. {titre[0]}")
        lignes += [f"    {suite}" for suite in titre[1:]]
        lignes.append(f"    [{' · '.join(etiquettes)}]  mots-clés : {', '.join(a['mots_cles'][:5])}")
        lignes.append("    " + textwrap.shorten(", ".join(a["sources"]), largeur - 4, placeholder=" …"))
        for art in a["articles"][:nb_articles]:
            lignes.append("      → " + textwrap.shorten(f"{art['titre']} ({art['source']})",
                                                       largeur - 8, placeholder=" …"))
        lignes.append("")
    return "\n".join(lignes)


_CSS = """
:root{--fond:#f6f4ef;--carte:#fff;--encre:#1d1b18;--doux:#6b665d;--trait:#e2ddd2;
--accent:#9c2f1c;--haute:#2f6b3a;--moyenne:#a06a12;--faible:#9c2f1c;--puce:#efeadf}
@media (prefers-color-scheme:dark){:root{--fond:#16150f;--carte:#201f19;--encre:#ece8df;
--doux:#a39d91;--trait:#38352c;--accent:#e0775f;--haute:#7cc28a;--moyenne:#e0b15a;
--faible:#e0775f;--puce:#2b2921}}
*{box-sizing:border-box}body{margin:0;background:var(--fond);color:var(--encre);
font:16px/1.5 Georgia,"Times New Roman",serif}
header{max-width:1100px;margin:0 auto;padding:32px 16px 8px;border-bottom:3px double var(--encre)}
h1{font-size:clamp(32px,6vw,56px);margin:0;letter-spacing:-.5px}
.sous{color:var(--doux);font:14px/1.4 system-ui,sans-serif;margin-top:6px}
main{max-width:1100px;margin:0 auto;padding:16px;display:grid;gap:16px;
grid-template-columns:repeat(auto-fill,minmax(min(100%,330px),1fr))}
article{background:var(--carte);border:1px solid var(--trait);border-radius:10px;padding:16px;
display:flex;flex-direction:column;gap:10px}
article.une{grid-column:1/-1}
article.une h2{font-size:clamp(22px,3.4vw,32px)}
.rang{font:700 13px system-ui,sans-serif;color:var(--accent);letter-spacing:.06em}
h2{font-size:19px;line-height:1.25;margin:0}
.badges{display:flex;flex-wrap:wrap;gap:6px;font:12px system-ui,sans-serif}
.badge{background:var(--puce);border-radius:999px;padding:2px 9px;color:var(--doux)}
.badge.haute{color:var(--haute)}.badge.moyenne{color:var(--moyenne)}.badge.faible{color:var(--faible)}
.badge.nouvelle{background:var(--accent);color:#fff}
.mots{font:13px system-ui,sans-serif;color:var(--doux)}
ul{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:6px}
li{font-size:14px;line-height:1.35}
li a{color:var(--encre);text-decoration:none;border-bottom:1px solid var(--trait)}
li a:hover{border-color:var(--accent)}
li .src{font:12px system-ui,sans-serif;color:var(--doux)}
.plus{font:12px system-ui,sans-serif;color:var(--doux)}
footer{max-width:1100px;margin:0 auto;padding:8px 16px 32px;color:var(--doux);
font:12px/1.5 system-ui,sans-serif}
"""


def page_html(une: dict[str, Any], nb_articles: int = 5) -> str:
    e = html.escape
    cartes = []
    for a in une["actualites"]:
        badges = [f'<span class="badge">{a["nb_sources"]} sources</span>',
                  f'<span class="badge">{a["nb_articles"]} articles</span>']
        if a["confiance"]:
            badges.append(f'<span class="badge {e(a["confiance"])}">confiance {e(a["confiance"])}</span>')
        if a["suivi"]:
            classe = " nouvelle" if a["suivi"] == "nouvelle" else ""
            badges.append(f'<span class="badge{classe}">{e(a["suivi"])}</span>')
        if a["evolution"]:
            badges.append(f'<span class="badge">{a["evolution"]:+d} articles</span>')
        liens = "".join(
            f'<li><a href="{e(art["lien"])}" target="_blank" rel="noopener">{e(art["titre"])}</a>'
            f' <span class="src">{e(art["source"])} · {_heure(art["publie_le"])}</span></li>'
            for art in a["articles"][:nb_articles]
        )
        reste = len(a["articles"]) - nb_articles
        plus = f'<div class="plus">et {reste} autres articles</div>' if reste > 0 else ""
        cartes.append(
            f'<article class="{"une" if a["rang"] == 1 else ""}">'
            f'<div class="rang">N° {a["rang"]}</div><h2>{e(a["titre"])}</h2>'
            f'<div class="badges">{"".join(badges)}</div>'
            f'<div class="mots">{e(" · ".join(a["mots_cles"][:5]))}</div>'
            f"<ul>{liens}</ul>{plus}</article>"
        )
    quand = une["execute_le"].astimezone(PARIS)
    return (
        "<!doctype html><html lang=\"fr\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>La une du jour</title><style>{_CSS}</style></head><body>"
        f"<header><h1>La une du jour</h1><div class=\"sous\">Les {len(une['actualites'])} "
        f"histoires les plus reprises par la presse · {quand.strftime('%d/%m/%Y à %H:%M')} "
        f"(Paris) · {une['nb_articles']} articles lus</div></header>"
        f"<main>{''.join(cartes)}</main>"
        f"<footer>Gazette M2Ops · run {e(une['run_id'])} · modèle {e(str(une['version']))}. "
        "Une actualité = des articles de plusieurs sources qui racontent la même histoire ; "
        "classement par nombre de sources. Confiance : cohésion du groupe (haute : articles "
        "très proches les uns des autres).</footer></body></html>"
    )


def main(argv: list[str] | None = None) -> int:
    from gazette.db import connexion

    parser = argparse.ArgumentParser(prog="python -m gazette.actualites")
    parser.add_argument("--run", help="run publié (défaut : le dernier)")
    parser.add_argument("--articles", type=int, default=0, help="articles à lister par actualité")
    parser.add_argument("--html", help="écrit la page « La une du jour » dans ce fichier")
    args = parser.parse_args(argv)
    with connexion() as conn:
        une = lire_actualites(conn, args.run)
    if args.html:
        cible = Path(args.html)
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(page_html(une, max(args.articles, 5)), encoding="utf-8")
        print(f"{cible} : {len(une['actualites'])} actualités (run {une['run_id']})")
    else:
        print(texte_terminal(une, args.articles))
    return 0


if __name__ == "__main__":
    sys.exit(main())
