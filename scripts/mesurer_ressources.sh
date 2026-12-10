#!/bin/sh
# Pic de mémoire et de CPU de chaque conteneur pendant une collecte complète (TD 8).
#   bash scripts/mesurer_ressources.sh [durée en secondes, 240 par défaut]
set -eu
duree=${1:-240}
releves=$(mktemp)
docker compose exec -T airflow airflow dags trigger collecte_sources >/dev/null 2>&1
echo "Collecte lancée, relevés pendant ${duree} s..."
fin=$(($(date +%s) + duree))
while [ "$(date +%s)" -lt "$fin" ]; do
  docker stats --no-stream --format '{{.Name}};{{.MemUsage}};{{.CPUPerc}}' >>"$releves"
  sleep 3
done
printf '%-24s %9s %9s %12s\n' conteneur "pic Mo" "pic CPU" plafond
awk -F';' '{
  split($2, a, " / "); m = a[1] + 0
  if (a[1] ~ /GiB/) m *= 1024; else if (a[1] ~ /KiB/) m /= 1024
  if (m >= mem[$1]) mem[$1] = m
  if ($3 + 0 >= cpu[$1]) cpu[$1] = $3 + 0
  plafond[$1] = a[2]
} END {
  for (n in mem) printf "%-24s %9.0f %8.0f%% %12s\n", n, mem[n], cpu[n], plafond[n]
}' "$releves" | sort -k2 -nr
rm -f "$releves"
docker inspect gazette-airflow --format 'airflow : tué faute de mémoire = {{.State.OOMKilled}}, redémarrages = {{.RestartCount}}'
