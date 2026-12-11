-- Rôles par usage (TD 8). Rejouable : lancé à chaque démarrage par le service db-roles.
-- gazette_lecture : édition de 7 h, métriques et Grafana. SELECT uniquement.
-- gazette_collecte : collecte, nettoyage, regroupement. Lit et écrit les données, mais ne
-- crée ni ne supprime de table (les migrations restent au compte propriétaire).
SELECT 'CREATE ROLE gazette_lecture LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gazette_lecture') \gexec
ALTER ROLE gazette_lecture LOGIN PASSWORD :'mdp';
GRANT CONNECT ON DATABASE :"base" TO gazette_lecture;
GRANT USAGE ON SCHEMA public TO gazette_lecture;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO gazette_lecture;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO gazette_lecture;

SELECT 'CREATE ROLE gazette_collecte LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gazette_collecte') \gexec
ALTER ROLE gazette_collecte LOGIN PASSWORD :'mdp_collecte';
GRANT CONNECT ON DATABASE :"base" TO gazette_collecte;
GRANT USAGE ON SCHEMA public TO gazette_collecte;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gazette_collecte;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gazette_collecte;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO gazette_collecte;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO gazette_collecte;
REVOKE INSERT, UPDATE, DELETE ON schema_migrations FROM gazette_collecte;

-- Base d'Airflow : seulement les deux tables lues par la supervision (durées, ordonnanceur).
\connect airflow
SELECT format('GRANT SELECT ON %I TO gazette_lecture', tablename)
FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('task_instance', 'job') \gexec
