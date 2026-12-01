-- 009 : cohesion des sujets (version 3.1.0 du modele, TD 6).
-- Similarite cosinus moyenne des articles d'un sujet avec son centre : un sujet fourre-tout
-- a une cohesion basse. Les sujets sous affichage.cohesion_min ne sont pas affiches.

ALTER TABLE themes ADD COLUMN cohesion DOUBLE PRECISION;

CREATE OR REPLACE VIEW themes_du_jour AS
    WITH dernier AS (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
    SELECT t.run_id, t.rang, t.nom, t.mots_cles, t.taille, COALESCE(t.affiche, true) AS affiche,
           t.cohesion
    FROM themes t JOIN dernier d USING (run_id)
    ORDER BY t.rang NULLS LAST, t.taille DESC;
