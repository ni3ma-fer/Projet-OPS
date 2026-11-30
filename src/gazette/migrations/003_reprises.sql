-- 003 : nombre de reprises d'un article propre (TD 4).
-- Un titre repris par d'autres journaux est gardé une seule fois (R09, R10) ; la colonne dit
-- combien de reprises ont été écartées : « cet article est repris par N autres titres ».

ALTER TABLE articles_propres
    ADD COLUMN nb_reprises INTEGER NOT NULL DEFAULT 0 CHECK (nb_reprises >= 0);

COMMENT ON COLUMN articles_propres.nb_reprises IS
    'Reprises du même titre par d''autres journaux, écartées par R09 / R10 (0 = jamais repris)';
