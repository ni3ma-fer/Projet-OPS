-- 010 : titre lisible d'un theme (version 3.2.0 du modele, TD 6).
-- Titre de l'article le plus central du sujet, sans prefixe de lieu ni de rubrique : le nom de
-- l'edition. `nom` garde les mots-cles (c-TF-IDF). Les runs d'avant 3.2.0 n'ont pas de titre :
-- la vue retombe alors sur `nom`.

ALTER TABLE themes ADD COLUMN titre TEXT;

CREATE OR REPLACE VIEW themes_du_jour AS
    WITH dernier AS (SELECT run_id FROM themes ORDER BY id DESC LIMIT 1)
    SELECT t.run_id, t.rang, t.nom, t.mots_cles, t.taille, COALESCE(t.affiche, true) AS affiche,
           t.cohesion, t.titre, COALESCE(t.titre, t.nom) AS nom_affiche
    FROM themes t JOIN dernier d USING (run_id)
    ORDER BY t.rang NULLS LAST, t.taille DESC;
