-- 005 : version de la bibliotheque d'embeddings qui a produit chaque vecteur (TD 5, C7.4).
-- Les vecteurs deja en cache n'ont pas de version enregistree : ils sont lus comme "inconnue".

ALTER TABLE embeddings ADD COLUMN version TEXT;
