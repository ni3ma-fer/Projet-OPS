-- 007 : grands thèmes (version 2.0.0 du modèle, TD 6).
-- Les sujets trouvés par le regroupement sont rangés dans une liste fixe de grands thèmes
-- (config/grands_themes.yaml). Les runs des versions 1.x n'en ont pas : colonne vide.

ALTER TABLE themes
    ADD COLUMN grand_theme            TEXT,
    ADD COLUMN similarite_grand_theme DOUBLE PRECISION;

-- La liste des grands thèmes du dernier run publié, avec leurs sujets.
CREATE VIEW grands_themes_du_jour AS
    WITH dernier AS (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
    SELECT t.run_id,
           COALESCE(t.grand_theme, '(version sans grands thèmes)') AS grand_theme,
           count(*)       AS nb_sujets,
           sum(t.taille)  AS nb_articles,
           string_agg(t.nom, ' | ' ORDER BY t.taille DESC) AS sujets
    FROM themes t JOIN dernier d USING (run_id)
    GROUP BY t.run_id, t.grand_theme
    ORDER BY nb_articles DESC;
