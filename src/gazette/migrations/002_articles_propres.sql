-- Migration 002 (TD 4) : Tables pour les articles nettoyés et les rapports de qualité

CREATE TABLE IF NOT EXISTS articles_propres (
    id BIGSERIAL PRIMARY KEY,
    source_slug VARCHAR(100) NOT NULL,
    titre TEXT NOT NULL,
    titre_normalise TEXT NOT NULL,
    resume TEXT,
    rubrique VARCHAR(150),
    url_canonique TEXT NOT NULL UNIQUE,
    empreinte_titre VARCHAR(64) NOT NULL UNIQUE,
    publie_le TIMESTAMPTZ NOT NULL,
    collecte_le TIMESTAMPTZ NOT NULL,
    nettoye_le TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    nb_reprises INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_articles_propres_publie_le
    ON articles_propres (publie_le DESC);

CREATE INDEX IF NOT EXISTS idx_articles_propres_source_slug
    ON articles_propres (source_slug);

CREATE TABLE IF NOT EXISTS rapports_qualite (
    id BIGSERIAL PRIMARY KEY,
    run_id VARCHAR(120) NOT NULL UNIQUE,
    execute_le TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fenetre_debut TIMESTAMPTZ NOT NULL,
    fenetre_fin TIMESTAMPTZ NOT NULL,
    nb_bruts_lus INTEGER NOT NULL DEFAULT 0,
    nb_retenus INTEGER NOT NULL DEFAULT 0,
    nb_rejetes INTEGER NOT NULL DEFAULT 0,
    rejets_par_regle JSONB NOT NULL DEFAULT '{}'::jsonb,
    rejets_par_source JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_rapports_qualite_execute_le
    ON rapports_qualite (execute_le DESC);