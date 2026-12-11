"""Alertes Prometheus des 7 derniers jours (rétention), pour docs/journal.md.

    docker compose exec -T airflow python - < scripts/historique_alertes.py
"""

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

fin = time.time()
requete = urllib.parse.urlencode({
    "query": 'ALERTS{alertstate="firing"}', "start": fin - 7 * 86400, "end": fin, "step": 60,
})
with urllib.request.urlopen(f"http://prometheus:9090/api/v1/query_range?{requete}", timeout=60) as r:
    series = json.load(r)["data"]["result"]

paris = ZoneInfo("Europe/Paris")
lignes = []
for serie in series:
    nom = serie["metric"]["alertname"]
    instants = [t for t, _ in serie["values"]]
    debut = precedent = instants[0]
    for t in instants[1:] + [None]:
        if t is None or t - precedent > 300:  # plus de 5 min sans alerte : nouvel épisode
            lignes.append((debut, precedent, nom))
            debut = t
        precedent = t

for debut, dernier, nom in sorted(lignes):
    d, f = (datetime.fromtimestamp(x, paris) for x in (debut, dernier))
    print(f"{d:%d/%m %H:%M} -> {f:%d/%m %H:%M}  {nom}")
print(f"{len(lignes)} épisode(s)")
