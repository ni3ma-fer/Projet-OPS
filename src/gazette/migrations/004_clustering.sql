-- 004 : vectorisation, regroupement thématique et traçabilité MLOps (TD 5).

CREATE TABLE embeddings (
    article_id TEXT NOT NULL REFERENCES articles_propres (id) ON DELETE CASCADE,
    modele     TEXT NOT NULL,
    dimension  INTEGER NOT NULL CHECK (dimension > 0),
    vecteur    DOUBLE PRECISION[] NOT NULL,
    cree_le    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, modele)
);

CREATE TABLE runs_clustering (
    run_id         TEXT PRIMARY KEY,
    execute_le     TIMESTAMPTZ NOT NULL DEFAULT now(),
    fenetre_debut  TIMESTAMPTZ NOT NULL,
    fenetre_fin    TIMESTAMPTZ NOT NULL,
    nb_articles    INTEGER NOT NULL CHECK (nb_articles >= 0),
    hash_entree    TEXT NOT NULL,
    modele_embed   TEXT NOT NULL,
    version_embed  TEXT NOT NULL,
    algorithme     TEXT NOT NULL,
    parametres     JSONB NOT NULL,
    nb_themes      INTEGER NOT NULL DEFAULT 0,
    taille_mediane DOUBLE PRECISION,
    part_bruit     DOUBLE PRECISION,
    silhouette     DOUBLE PRECISION,
    artefacts      JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX runs_clustering_execute_le ON runs_clustering (execute_le DESC);

CREATE TABLE themes (
    id         BIGSERIAL PRIMARY KEY,
    run_id     TEXT NOT NULL REFERENCES runs_clustering (run_id) ON DELETE CASCADE,
    topic_num  INTEGER NOT NULL,
    nom        TEXT NOT NULL,
    mots_cles  TEXT[] NOT NULL,
    taille     INTEGER NOT NULL CHECK (taille >= 0),
    UNIQUE (run_id, topic_num)
);
CREATE INDEX themes_run_id ON themes (run_id);

CREATE TABLE articles_themes (
    article_id  TEXT NOT NULL REFERENCES articles_propres (id) ON DELETE CASCADE,
    theme_id    BIGINT NOT NULL REFERENCES themes (id) ON DELETE CASCADE,
    run_id      TEXT NOT NULL REFERENCES runs_clustering (run_id) ON DELETE CASCADE,
    probabilite DOUBLE PRECISION,
    PRIMARY KEY (article_id, run_id)
);
CREATE INDEX articles_themes_theme_id ON articles_themes (theme_id);