-- 006 : évaluation des runs, registre des versions du modèle, relectures humaines (TD 6).

-- Chaque run porte la version qui l'a produit et le verdict de l'évaluation.
ALTER TABLE runs_clustering
    ADD COLUMN version_modele TEXT,
    ADD COLUMN verdict        TEXT CHECK (verdict IN ('accepte', 'recale', 'revue')),
    ADD COLUMN evaluation     JSONB,
    ADD COLUMN evalue_le      TIMESTAMPTZ;

-- Le registre : une ligne par version (= un jeu de paramètres de config/clustering.yaml).
CREATE TABLE versions_modele (
    version    TEXT PRIMARY KEY,
    statut     TEXT NOT NULL CHECK (statut IN ('candidat', 'production', 'retiree', 'recalee')),
    parametres JSONB NOT NULL,
    empreinte  TEXT NOT NULL,
    run_id     TEXT REFERENCES runs_clustering (run_id) ON DELETE SET NULL,
    origine    TEXT,
    cree_le    TIMESTAMPTZ NOT NULL DEFAULT now(),
    promue_le  TIMESTAMPTZ,
    par_qui    TEXT
);
-- Une seule version en service à la fois.
CREATE UNIQUE INDEX versions_modele_une_production ON versions_modele ((statut))
    WHERE statut = 'production';

-- « Quelle version tourne ce matin, et avec quels paramètres ? » : une requête.
CREATE VIEW version_en_service AS
    SELECT version, parametres, promue_le, par_qui, run_id
    FROM versions_modele
    WHERE statut = 'production';

-- Chaque changement de statut est une action tracée (qui, quand, pourquoi).
CREATE TABLE registre_evenements (
    id         BIGSERIAL PRIMARY KEY,
    le         TIMESTAMPTZ NOT NULL DEFAULT now(),
    version    TEXT NOT NULL REFERENCES versions_modele (version),
    action     TEXT NOT NULL
               CHECK (action IN ('enregistrement', 'promotion', 'retour_arriere', 'recale', 'retrait')),
    de_statut  TEXT,
    vers_statut TEXT NOT NULL,
    par_qui    TEXT NOT NULL,
    motif      TEXT,
    run_id     TEXT
);
CREATE INDEX registre_evenements_le ON registre_evenements (le DESC);

-- Relecture humaine d'un échantillon : l'article est-il dans le bon thème ?
CREATE TABLE relectures (
    run_id      TEXT NOT NULL REFERENCES runs_clustering (run_id) ON DELETE CASCADE,
    article_id  TEXT NOT NULL,
    theme       TEXT NOT NULL,
    bien_place  BOOLEAN NOT NULL,
    relu_par    TEXT NOT NULL,
    relu_le     TIMESTAMPTZ NOT NULL DEFAULT now(),
    commentaire TEXT,
    PRIMARY KEY (run_id, article_id)
);
