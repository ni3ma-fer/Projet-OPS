-- Rôles par usage (TD 8). Rejouable : lancé à chaque démarrage par le service db-roles.
-- gazette_lecture : édition de 7 h, métriques et Grafana. SELECT uniquement.
SELECT 'CREATE ROLE gazette_lecture LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gazette_lecture') \gexec
ALTER ROLE gazette_lecture LOGIN PASSWORD :'mdp';
GRANT CONNECT ON DATABASE :"base" TO gazette_lecture;
GRANT USAGE ON SCHEMA public TO gazette_lecture;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO gazette_lecture;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO gazette_lecture;

-- Base d'Airflow : seulement les deux tables lues par la supervision (durées, ordonnanceur).
\connect airflow
SELECT format('GRANT SELECT ON %I TO gazette_lecture', tablename)
FROM pg_tables WHERE schemaname = 'public' AND tablename IN ('task_instance', 'job') \gexec
