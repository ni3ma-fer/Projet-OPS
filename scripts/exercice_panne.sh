#!/bin/sh
# Exercice de panne (TD 8) : coupe la base et chronomètre. La réparation est faite à la
# main, comme en vrai, en suivant docs/runbook.md (section D).
set -eu

sonne() {
  curl -s -G http://localhost:9090/api/v1/query \
    --data-urlencode 'query=ALERTS{alertname="BaseInjoignable",alertstate="firing"}' |
    grep -q BaseInjoignable
}

debut=$(date +%s)
echo "$(date +%T)  coupure de la base"
docker compose stop postgres >/dev/null 2>&1

until sonne; do sleep 5; done
alerte=$(date +%s)
echo "$(date +%T)  ALERTE après $((alerte - debut)) s : attends le mail, puis répare avec le runbook (section D)"

while sonne; do sleep 5; done
fin=$(date +%s)
echo "$(date +%T)  alerte résolue"
echo "Détection : $((alerte - debut)) s ; rétablissement après l'alerte : $((fin - alerte)) s ; panne totale : $((fin - debut)) s"
docker compose ps -a --format '{{.Service}} : {{.State}}' postgres airflow
