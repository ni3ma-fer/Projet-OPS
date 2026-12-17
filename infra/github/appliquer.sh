#!/usr/bin/env bash
# Protection de la branche main, décrite dans protection-main.json (TD 9).
# À lancer par le propriétaire du dépôt, après « gh auth login ».
#   bash infra/github/appliquer.sh            applique la règle
#   bash infra/github/appliquer.sh verifier   dit si main est protégée (dérive)
set -euo pipefail
cd "$(dirname "$0")"
DEPOT=ni3ma-fer/Projet-OPS

if [ "${1:-}" = "verifier" ]; then
  gh api "repos/$DEPOT/branches/main" --jq 'if .protected then "main : protégée" else "main : NON protégée" end'
  exit 0
fi
gh api -X PUT "repos/$DEPOT/branches/main/protection" --input protection-main.json >/dev/null
echo "Règle appliquée sur $DEPOT, branche main."
