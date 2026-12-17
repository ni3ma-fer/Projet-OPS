#!/usr/bin/env bash
# Ce qui est chiffré en transit et au repos : constaté sur l'installation en service (TD 9).
set -uo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
lire() { { grep "^$1=" .env || true; } | head -n 1 | cut -d= -f2- | tr -d '\r'; }
sql() { docker compose exec -T postgres psql -U "$(lire POSTGRES_USER)" -d "$(lire POSTGRES_DB)" -tAc "$1" | tr -d '\r'; }

echo "== Vers les sources (TLS, certificat vérifié) et vers le serveur de mail"
docker compose exec -T airflow python - <<'PY'
import os, smtplib, ssl, urllib.request
from gazette.collect import USER_AGENT
from gazette.sources import lire_sources

ok, autres = 0, []
for s in lire_sources():
    url, nom = s["url"], s["nom"]
    try:
        requete = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(requete, timeout=15) as r:
            if r.geturl().startswith("https://"):
                ok += 1
            else:
                autres.append(f"{nom} : redirigé en clair")
    except Exception as e:  # on veut la liste, pas un arrêt
        autres.append(f"{nom} : {type(e).__name__} {getattr(e, 'code', '')}")
print(f"{ok} sources lues en HTTPS")
for a in autres:
    print("  à regarder :", a)

hote = os.getenv("ALERTE_SMTP_HOST")
if not hote:
    print("mail : aucun serveur configuré")
else:
    port = int(os.getenv("ALERTE_SMTP_PORT", "587"))
    contexte = ssl.create_default_context()
    if port == 465:
        serveur = smtplib.SMTP_SSL(hote, port, timeout=15, context=contexte)
    else:
        serveur = smtplib.SMTP(hote, port, timeout=15)
        serveur.starttls(context=contexte)
    print(f"mail : {hote}:{port} en {serveur.sock.version()}")
    serveur.quit()
PY

echo "== Vers la base"
echo "ssl du serveur PostgreSQL : $(sql 'SHOW ssl')"
echo "connexions réseau chiffrées / en clair : $(sql "SELECT count(*) FILTER (WHERE s.ssl), count(*) FILTER (WHERE NOT s.ssl) FROM pg_stat_ssl s JOIN pg_stat_activity a USING (pid) WHERE a.client_addr IS NOT NULL")"
echo "stockage des mots de passe : $(sql 'SHOW password_encryption')"

echo "== Au repos"
dernier=$(ls -1 data/sauvegardes/base-*.dump 2>/dev/null | tail -n 1)
if [ -n "$dernier" ] && [ "$(head -c 5 "$dernier")" = PGDMP ]; then
  echo "sauvegarde $(basename "$dernier") : NON chiffrée (format pg_dump lisible)"
else
  echo "sauvegarde : aucune, ou format inconnu"
fi
echo "disque du poste (base, sauvegardes, volumes) : à lire dans Windows, Paramètres, chiffrement de l'appareil ou BitLocker"

echo "== Ports publiés sur le poste"
docker compose --profile monitoring ps --format '{{.Service}} {{.Ports}}' | grep -- '->' | tr -d '\r'
