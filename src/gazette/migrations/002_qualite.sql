-- 002 : nettoyage et qualité (TD 4).
-- Un passage de qualité lit le brut, garde les articles propres, trace les rejets avec leur
-- règle, et enregistre ses contrôles. Traçabilité : `id` = identifiant de la ligne du brut
-- (sha256(slug + lien)), `fichier_brut` = fichier JSON Lines d'où elle vient.

CREATE TABLE passages_qualite (
    id        BIGSERIAL PRIMARY KEY,
    debut     TIMESTAMPTZ NOT NULL,
    fin       TIMESTAMPTZ,
    entres    INTEGER NOT NULL DEFAULT 0 CHECK (entres >= 0),
    gardes    INTEGER NOT NULL DEFAULT 0 CHECK (gardes >= 0),
    rejetes   INTEGER NOT NULL DEFAULT 0 CHECK (rejetes >= 0),
    bilan     JSONB
);

CREATE TABLE articles_propres (
    id           TEXT PRIMARY KEY,
    source       TEXT NOT NULL,
    lien         TEXT NOT NULL,
    titre        TEXT NOT NULL CHECK (titre <> ''),
    extrait      TEXT NOT NULL DEFAULT '' CHECK (char_length(extrait) <= 300),
    rubrique     TEXT,
    publie_le    TIMESTAMPTZ NOT NULL,
    recupere_le  TIMESTAMPTZ NOT NULL,
    cle_titre    TEXT NOT NULL,
    fichier_brut TEXT NOT NULL,
    passage_id   BIGINT NOT NULL REFERENCES passages_qualite (id),
    nettoye_le   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX articles_propres_publie_le ON articles_propres (publie_le);
CREATE INDEX articles_propres_source ON articles_propres (source);

CREATE TABLE rejets (
    id           TEXT PRIMARY KEY,
    source       TEXT NOT NULL,
    lien         TEXT,
    titre        TEXT NOT NULL DEFAULT '',
    publie_le    TIMESTAMPTZ,
    regle        TEXT NOT NULL,
    detail       TEXT,
    fichier_brut TEXT NOT NULL,
    passage_id   BIGINT NOT NULL REFERENCES passages_qualite (id),
    rejete_le    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX rejets_regle ON rejets (regle);
CREATE INDEX rejets_passage ON rejets (passage_id);

CREATE TABLE controles (
    passage_id BIGINT NOT NULL REFERENCES passages_qualite (id),
    nom        TEXT NOT NULL,
    ok         BOOLEAN NOT NULL,
    valeur     DOUBLE PRECISION,
    seuil      DOUBLE PRECISION,
    detail     TEXT,
    PRIMARY KEY (passage_id, nom)
);

COMMENT ON TABLE articles_propres IS 'Articles gardés après normalisation et règles (rétention 90 jours)';
COMMENT ON TABLE rejets IS 'Articles écartés, avec la règle qui les a écartés (rétention 30 jours)';
COMMENT ON COLUMN articles_propres.id IS 'Identifiant de la ligne du brut : sha256(slug + lien), 16 car.';
COMMENT ON COLUMN rejets.regle IS 'Identifiant de règle (R01_publi…), voir docs/qualite.md';
COMMENT ON TABLE controles IS 'Faits vérifiés après chaque passage : un ok faux déclenche l''alerte';
