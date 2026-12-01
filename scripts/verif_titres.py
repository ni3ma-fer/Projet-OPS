"""Verification (lecture seule) : chaque titre de theme est-il un vrai titre d'article du theme ?

Pour les themes affiches du dernier run : on cherche, parmi les articles du theme, celui dont le
titre (une fois nettoye) est exactement le titre du theme. On affiche son journal, son lien et
deux autres titres du meme theme pour juger la coherence.

    docker exec -i gazette-airflow python - < scripts/verif_titres.py
"""
from gazette.clustering import nettoyer_titre
from gazette.db import connexion

with connexion() as conn, conn.cursor() as cur:
    cur.execute("SELECT run_id FROM themes ORDER BY id DESC LIMIT 1")
    run_id = cur.fetchone()[0]
    cur.execute(
        "SELECT id, rang, titre, taille FROM themes WHERE run_id = %s AND affiche ORDER BY rang",
        (run_id,),
    )
    themes = cur.fetchall()
    print(f"run {run_id} : {len(themes)} themes affiches\n")
    inventes = 0
    for theme_id, rang, titre, taille in themes:
        cur.execute(
            """
            SELECT a.titre, a.source, a.lien, a.publie_le
            FROM articles_themes at JOIN articles_propres a ON a.id = at.article_id
            WHERE at.theme_id = %s
            """,
            (theme_id,),
        )
        arts = cur.fetchall()
        trouve = [a for a in arts if nettoyer_titre(a[0]) == titre]
        if not trouve:
            inventes += 1
        autres = [a[0] for a in arts if nettoyer_titre(a[0]) != titre][:2]
        print(f"#{rang} ({taille} articles) {titre}")
        if trouve:
            a = trouve[0]
            print(f"    OK  = titre de {a[1]} ({a[3]:%Y-%m-%d %H:%M} UTC)  {a[2]}")
        else:
            print("    !!  AUCUN article du theme n'a ce titre")
        for x in autres:
            print(f"    autre titre du theme : {x}")
        print()
    print(f"Titres sans article correspondant : {inventes} / {len(themes)}")
