#!/usr/bin/env bash
# La base accepte-t-elle encore les mots de passe publiés dans l'historique git ?
# Aucun secret ici : les valeurs sont relues dans le commit ab0d982 et ne sont pas affichées.
# Code de sortie : 0 = tous refusés, 1 = au moins un accepté, 2 = test impossible.
set -u
cd "$(dirname "$0")/.."

code=0
for paire in "POSTGRES_PASSWORD gazette gazette" "AIRFLOW_DB_PASSWORD airflow airflow"; do
  read -r variable role base <<<"$paire"
  ancien=$(git show ab0d982:.env.example | grep "^$variable=" | cut -d= -f2- | tr -d '\r')
  [ -n "$ancien" ] || { echo "$role : valeur introuvable dans l'historique"; exit 2; }
  # -h postgres : connexion par le réseau, donc mot de passe exigé (en local, la base fait confiance).
  if sortie=$(docker compose exec -T -e PGPASSWORD="$ancien" postgres \
      psql -h postgres -U "$role" -d "$base" -tAc "select 1" 2>&1); then
    echo "$role : ancien mot de passe ACCEPTE"
    code=1
  elif grep -q "password authentication failed" <<<"$sortie"; then
    echo "$role : refuse"
  else
    echo "$role : test impossible : $sortie"
    exit 2
  fi
done
exit $code
