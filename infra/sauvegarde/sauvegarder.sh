#!/bin/sh
# Sauvegarde quotidienne (TD 8) : base métier (pg_dump) et éditions publiées.
# Tourne en boucle : une sauvegarde par jour, dès 7 h UTC ; si la machine était éteinte,
# elle est faite au rallumage. Les fichiers de plus de GARDE_JOURS jours sont supprimés.
set -u
DEST=/data/sauvegardes
mkdir -p "$DEST"

sauvegarder() {
  horodatage=$(date -u +%Y%m%dT%H%M%SZ)
  debut=$(date +%s)
  base="$DEST/base-$horodatage.dump"
  editions="$DEST/editions-$horodatage.tar.gz"
  pg_dump --format=custom --file="$base.tmp" && mv "$base.tmp" "$base" &&
  tar -czf "$editions.tmp" -C /data editions && mv "$editions.tmp" "$editions" &&
  find "$DEST" -type f \( -name 'base-*' -o -name 'editions-*' \) -mtime +"$GARDE_JOURS" -delete &&
  taille=$(($(stat -c %s "$base") + $(stat -c %s "$editions"))) &&
  printf 'gazette_sauvegarde_derniere_timestamp_seconds %s\ngazette_sauvegarde_taille_octets %s\n' \
    "$(date +%s)" "$taille" > "$DEST/sauvegarde.prom" &&
  echo "{\"evenement\": \"sauvegarde\", \"base\": \"$base\", \"octets\": $taille, \"duree_s\": $(($(date +%s) - debut))}"
}

if [ "${1:-}" = "une-fois" ]; then
  sauvegarder
  exit $?
fi

while true; do
  if [ "$(date -u +%H)" -ge 7 ] && ! ls "$DEST"/base-"$(date -u +%Y%m%d)"T*.dump >/dev/null 2>&1; then
    sauvegarder || echo '{"evenement": "sauvegarde_echec"}'
  fi
  sleep 900
done
