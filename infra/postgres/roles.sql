-- Rôles par usage (TD 8). Rejouable : lancé à chaque démarrage par le service db-roles.
-- gazette_lecture : tableau de bord Grafana, SELECT uniquement.
SELECT 'CREATE ROLE gazette_lecture LOGIN'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gazette_lecture') \gexec
ALTER ROLE gazette_lecture LOGIN PASSWORD :'mdp';
GRANT CONNECT ON DATABASE :"base" TO gazette_lecture;
GRANT USAGE ON SCHEMA public TO gazette_lecture;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO gazette_lecture;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO gazette_lecture;
