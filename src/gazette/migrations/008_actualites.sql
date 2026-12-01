-- 008 : actualités du jour (version 3.0.0 du modèle, TD 6).
-- Chaque « thème » d'un run v3 est une actualité : un groupe d'articles qui racontent la
-- même histoire, couverte par plusieurs sources. topic_num = rang (1 = la plus reprise).
-- Les runs des versions 1.x et 2.x n'ont pas ces colonnes remplies.

ALTER TABLE themes
    ADD COLUMN nb_sources      INTEGER,
    ADD COLUMN cohesion        DOUBLE PRECISION,
    ADD COLUMN article_central TEXT;

-- Les actualités du dernier run publié, dans l'ordre (les plus reprises d'abord).
CREATE VIEW actualites_du_jour AS
    WITH dernier AS (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
    SELECT t.run_id,
           t.topic_num  AS rang,
           t.nom        AS actualite,
           t.nb_sources,
           t.taille     AS nb_articles,
           t.mots_cles,
           t.cohesion,
           (SELECT string_agg(DISTINCT a.source, ', ')
              FROM articles_themes at JOIN articles_propres a ON a.id = at.article_id
             WHERE at.theme_id = t.id) AS sources
    FROM themes t JOIN dernier d USING (run_id)
    ORDER BY t.topic_num;
