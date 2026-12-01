-- 009 : suivi des actualités d'un run à l'autre et niveau de confiance (version 3.1.0).
-- Une actualité qui continue garde le même suivi_id et sa date de première apparition :
-- la gazette peut dire « nouvelle » ou « 2e jour », et la liste ne repart plus de zéro
-- toutes les 30 minutes.

ALTER TABLE themes
    ADD COLUMN score_confiance   DOUBLE PRECISION,
    ADD COLUMN confiance         TEXT CHECK (confiance IN ('haute', 'moyenne', 'faible')),
    ADD COLUMN suivi_id          TEXT,
    ADD COLUMN premiere_vue      TIMESTAMPTZ,
    ADD COLUMN taille_precedente INTEGER;
CREATE INDEX themes_suivi_id ON themes (suivi_id);

DROP VIEW actualites_du_jour;
CREATE VIEW actualites_du_jour AS
    WITH dernier AS (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
    SELECT t.run_id,
           t.topic_num  AS rang,
           t.nom        AS actualite,
           t.nb_sources,
           t.taille     AS nb_articles,
           t.confiance,
           t.score_confiance,
           CASE
               WHEN t.premiere_vue IS NULL THEN NULL
               WHEN r.execute_le - t.premiere_vue < interval '1 hour' THEN 'nouvelle'
               WHEN r.execute_le - t.premiere_vue < interval '24 hours'
                   THEN 'depuis ' || extract(hour FROM r.execute_le - t.premiere_vue)::int || ' h'
               ELSE (date_part('day', r.execute_le - t.premiere_vue)::int + 1) || 'e jour'
           END          AS suivi,
           t.taille - t.taille_precedente AS evolution,
           t.mots_cles,
           t.cohesion,
           (SELECT string_agg(DISTINCT a.source, ', ')
              FROM articles_themes at JOIN articles_propres a ON a.id = at.article_id
             WHERE at.theme_id = t.id) AS sources
    FROM themes t
    JOIN dernier d USING (run_id)
    JOIN runs_clustering r ON r.run_id = t.run_id
    ORDER BY t.topic_num;
