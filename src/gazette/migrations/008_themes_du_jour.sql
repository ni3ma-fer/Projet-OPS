-- 008 : themes du jour (version 3.0.0 du modele, TD 6).
-- Plus de liste fixe de grands themes : les themes affiches sont les sujets les plus gros du
-- run. `rang` classe les sujets par taille, `affiche` marque ceux qui sont dans l'edition
-- (parametre affichage.nb_themes de config/clustering.yaml). Runs anterieurs : colonnes vides.

ALTER TABLE themes
    ADD COLUMN rang    INTEGER,
    ADD COLUMN affiche BOOLEAN;

-- Les themes du dernier run publie, dans l'ordre de l'edition, avec leurs mots-cles.
CREATE VIEW themes_du_jour AS
    WITH dernier AS (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
    SELECT t.run_id, t.rang, t.nom, t.mots_cles, t.taille, COALESCE(t.affiche, true) AS affiche
    FROM themes t JOIN dernier d USING (run_id)
    ORDER BY t.rang NULLS LAST, t.taille DESC;
