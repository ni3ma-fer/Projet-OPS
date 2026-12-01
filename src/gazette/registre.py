"""Registre des versions du modèle de regroupement (TD 6).

Une version = un jeu de paramètres de config/clustering.yaml (champ `version`).
Statuts : candidat -> production (une seule à la fois) -> retiree ; ou candidat -> recalee.
Chaque changement de statut est écrit dans `registre_evenements` (qui, quand, pourquoi).

Le pipeline lit les paramètres de la version `production` ici, pas dans le fichier.

    python -m gazette.registre etat                     # quelle version tourne, avec quels paramètres
    python -m gazette.registre historique               # les dernières actions du registre
    python -m gazette.registre retour-arriere --par NOM --motif "..."
    python -m gazette.registre promouvoir VERSION --par NOM --motif "..."
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from typing import Any

from psycopg.types.json import Json


def empreinte(parametres: dict[str, Any]) -> str:
    """Empreinte des paramètres (hors champ `version`) : détecte un changement non versionné."""
    sans_version = {k: v for k, v in parametres.items() if k != "version"}
    texte = json.dumps(sans_version, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()[:12]


def _ligne(cur) -> dict[str, Any] | None:
    ligne = cur.fetchone()
    if ligne is None:
        return None
    return dict(zip([c.name for c in cur.description], ligne, strict=True))


def lire(conn, version: str) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM versions_modele WHERE version = %s", (version,))
        return _ligne(cur)


def version_en_service(conn) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM versions_modele WHERE statut = 'production'")
        return _ligne(cur)


def candidat(conn) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM versions_modele WHERE statut = 'candidat' ORDER BY cree_le DESC LIMIT 1"
        )
        return _ligne(cur)


def _evenement(cur, version, action, de, vers, par_qui, motif=None, run_id=None) -> None:
    cur.execute(
        """
        INSERT INTO registre_evenements (version, action, de_statut, vers_statut, par_qui, motif, run_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (version, action, de, vers, par_qui, motif, run_id),
    )


def synchroniser(conn, cfg_fichier: dict[str, Any], par_qui: str = "pipeline") -> dict[str, Any]:
    """Enregistre comme candidate la version décrite par config/clustering.yaml si elle est nouvelle.

    C'est ce qui fait qu'un merge déploie : le fichier mergé arrive dans le conteneur, le
    pipeline le voit au démarrage et l'enregistre ; l'évaluation décide ensuite.
    Renvoie {"action": "enregistree" | "connue" | "conflit", ...}.
    """
    version = str(cfg_fichier.get("version") or "")
    if not version:
        return {"action": "conflit", "motif": "config/clustering.yaml n'a pas de champ version"}
    emp = empreinte(cfg_fichier)
    existante = lire(conn, version)
    if existante:
        if existante["empreinte"] != emp:
            return {
                "action": "conflit",
                "version": version,
                "motif": f"les paramètres de la version {version} ont changé sans changer de "
                         "numéro : ignorés, la version en service continue",
            }
        return {"action": "connue", "version": version, "statut": existante["statut"]}
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO versions_modele (version, statut, parametres, empreinte, origine)
            VALUES (%s, 'candidat', %s, %s, 'config/clustering.yaml')
            """,
            (version, Json(cfg_fichier), emp),
        )
        _evenement(cur, version, "enregistrement", None, "candidat", par_qui,
                   "nouvelle version dans config/clustering.yaml")
    return {"action": "enregistree", "version": version, "statut": "candidat"}


def promouvoir(
    conn,
    version: str,
    par_qui: str,
    motif: str | None = None,
    run_id: str | None = None,
    action: str = "promotion",
) -> dict[str, Any]:
    """Met `version` en production ; l'ancienne version en service passe `retiree`."""
    cible = lire(conn, version)
    if cible is None:
        raise ValueError(f"version inconnue : {version}")
    if cible["statut"] == "production":
        return {"version": version, "inchange": True}
    actuelle = version_en_service(conn)
    with conn.transaction(), conn.cursor() as cur:
        if actuelle:
            cur.execute(
                "UPDATE versions_modele SET statut = 'retiree' WHERE version = %s",
                (actuelle["version"],),
            )
            _evenement(cur, actuelle["version"], "retrait", "production", "retiree", par_qui,
                       f"remplacée par {version}")
        cur.execute(
            """
            UPDATE versions_modele
            SET statut = 'production', promue_le = now(), par_qui = %s,
                run_id = COALESCE(%s, run_id)
            WHERE version = %s
            """,
            (par_qui, run_id, version),
        )
        _evenement(cur, version, action, cible["statut"], "production", par_qui, motif, run_id)
    return {"version": version, "precedente": actuelle["version"] if actuelle else None}


def recaler(conn, version: str, par_qui: str, motif: str, run_id: str | None = None) -> None:
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "UPDATE versions_modele SET statut = 'recalee', run_id = %s WHERE version = %s",
            (run_id, version),
        )
        _evenement(cur, version, "recale", "candidat", "recalee", par_qui, motif, run_id)


def version_precedente(conn) -> str | None:
    """La dernière version qui a été en production avant celle en service."""
    actuelle = version_en_service(conn)
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT version FROM registre_evenements
            WHERE vers_statut = 'production' AND version <> %s
            ORDER BY le DESC, id DESC LIMIT 1
            """,
            (actuelle["version"] if actuelle else "",),
        )
        ligne = cur.fetchone()
    return ligne[0] if ligne else None


def retour_arriere(
    conn, par_qui: str, motif: str, vers: str | None = None
) -> dict[str, Any]:
    """Revient à la version précédente (ou à `vers`). Une commande, tracée dans le registre."""
    cible = vers or version_precedente(conn)
    if cible is None:
        raise ValueError("aucune version précédente dans le registre")
    return promouvoir(conn, cible, par_qui, motif, action="retour_arriere")


def historique(conn, limite: int = 15) -> list[tuple]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT le, version, action, de_statut, vers_statut, par_qui, motif
            FROM registre_evenements ORDER BY le DESC, id DESC LIMIT %s
            """,
            (limite,),
        )
        return cur.fetchall()


def _afficher_etat(conn) -> None:
    v = version_en_service(conn)
    if v is None:
        print("aucune version en production")
    else:
        p = v["parametres"]
        print(f"en service : version {v['version']} (promue le {v['promue_le']:%d/%m/%Y %H:%M} "
              f"par {v['par_qui']}, run {v['run_id']})")
        print(f"  modèle {p['embeddings']['modele']}, umap {p['umap']}, hdbscan {p['hdbscan']}")
    c = candidat(conn)
    if c:
        print(f"candidate : version {c['version']} (enregistrée le {c['cree_le']:%d/%m/%Y %H:%M})")
    with conn.cursor() as cur:
        cur.execute("SELECT version, statut FROM versions_modele ORDER BY cree_le")
        print("registre : " + ", ".join(f"{ver} ({st})" for ver, st in cur.fetchall()))


def main(argv: list[str] | None = None) -> int:
    from gazette.db import connexion
    from gazette.migrations import appliquer

    parser = argparse.ArgumentParser(prog="python -m gazette.registre")
    sous = parser.add_subparsers(dest="commande", required=True)
    sous.add_parser("etat", help="la version en service et ses paramètres")
    sous.add_parser("historique", help="les dernières actions du registre")
    p = sous.add_parser("retour-arriere", help="revenir à la version précédente")
    p.add_argument("--vers", help="version cible (défaut : la précédente)")
    p.add_argument("--par", required=True)
    p.add_argument("--motif", required=True)
    p = sous.add_parser("promouvoir", help="mettre une version en production (à la main)")
    p.add_argument("version")
    p.add_argument("--par", required=True)
    p.add_argument("--motif", required=True)
    args = parser.parse_args(argv)

    with connexion(autocommit=True) as conn:
        appliquer(conn)
        if args.commande == "retour-arriere":
            r = retour_arriere(conn, args.par, args.motif, args.vers)
            print(f"retour arrière : {r.get('precedente')} -> {r['version']}")
        elif args.commande == "promouvoir":
            r = promouvoir(conn, args.version, args.par, args.motif)
            print(f"promotion : {r.get('precedente')} -> {r['version']}")
        if args.commande == "historique":
            for le, ver, action, de, vers, par, motif in historique(conn):
                print(f"{le:%d/%m %H:%M}  {ver:<8} {action:<15} {de or '-':>10} -> {vers:<10} "
                      f"{par:<20} {motif or ''}")
        else:
            _afficher_etat(conn)
    return 0


if __name__ == "__main__":
    sys.exit(main())
