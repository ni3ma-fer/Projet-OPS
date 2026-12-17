#!/bin/sh
# Test de restauration (TD 8) : la dernière sauvegarde est rechargée dans un serveur
# PostgreSQL vide, créé dans ce conteneur jetable. La base en service est seulement lue,
# pour comparer le nombre de lignes.
set -eu
DEST=/data/sauvegardes
base=$(ls -1 "$DEST"/base-*.dump | tail -n 1)
editions=$(ls -1 "$DEST"/editions-*.tar.gz | tail -n 1)
debut=$(date +%s)

initdb -D /tmp/pg -U "$PGUSER" >/dev/null
pg_ctl -D /tmp/pg -o "-k /tmp -c listen_addresses=''" -l /tmp/pg.log -w start >/dev/null
createdb -h /tmp "$PGDATABASE"
pg_restore -h /tmp -d "$PGDATABASE" --no-owner --no-privileges --exit-on-error "$base"
mkdir -p /tmp/restaure
tar -xzf "$editions" -C /tmp/restaure
duree=$(($(date +%s) - debut))

echo "Sauvegarde : $(basename "$base") et $(basename "$editions")"
echo "Table                     restaurée   en service"
for t in $(psql -h /tmp -Atc "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"); do
  printf '%-24s %10s %12s\n' "$t" \
    "$(psql -h /tmp -Atc "SELECT count(*) FROM $t")" \
    "$(psql -Atc "SELECT count(*) FROM $t")"
done
echo "Éditions restaurées : $(find /tmp/restaure/editions -maxdepth 1 -name '????-??-??.html' | wc -l)"
echo "Durée de la restauration : ${duree} s"
pg_ctl -D /tmp/pg stop >/dev/null
