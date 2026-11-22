#!/usr/bin/env bash
# Pull one dashboard from Grafana into dashboards/<folder>/<uid>.json, ready to commit.
#
#   scripts/pull.sh <uid>            folder = the dashboard's Grafana folder
#   scripts/pull.sh <uid> <folder>   for a dashboard still in "Dashboards" (no folder), or to move it
#
# GRAFANA_URL defaults to the local Compose Grafana (anonymous Admin, so no token). For the EKS Grafana,
# port-forward it and pass a token in GRAFANA_TOKEN; the script reads it from the environment, never argv.
#
# Writes the dashboard as Grafana returns it, minus `id` and `version`: both change on every save and
# would only add noise to the diff. `uid` is kept: it is the dashboard's identity in both Grafanas.
set -euo pipefail

uid=${1:?usage: scripts/pull.sh <uid> [folder]}
grafana_url=${GRAFANA_URL:-http://localhost:3000}
repo_root=$(cd "$(dirname "$0")/.." && pwd)

auth_header=()
if [[ -n "${GRAFANA_TOKEN:-}" ]]; then
  auth_header=(-H "Authorization: Bearer ${GRAFANA_TOKEN}")
fi

# ${arr[@]+...}: macOS bash 3.2 treats an empty array as unset under `set -u`.
response=$(curl -sS --fail-with-body ${auth_header[@]+"${auth_header[@]}"} "${grafana_url}/api/dashboards/uid/${uid}")

folder=${2:-$(jq -r '.meta.folderTitle // empty' <<<"$response")}
if [[ -z "$folder" || "$folder" == "General" || "$folder" == "Dashboards" ]]; then
  echo "Dashboard ${uid} has no folder. Pass one: scripts/pull.sh ${uid} <folder>" >&2
  exit 1
fi
if [[ ! "$folder" =~ ^[a-z0-9-]+$ ]]; then
  echo "Folder '${folder}' must be lowercase letters, digits and dashes (it becomes a directory and a ConfigMap name)." >&2
  exit 1
fi

# A dashboard moved to another folder in the UI: drop its old file, so the uid stays unique.
find "${repo_root}/dashboards" -name "${uid}.json" -not -path "*/${folder}/*" -print -delete

mkdir -p "${repo_root}/dashboards/${folder}"
target="${repo_root}/dashboards/${folder}/${uid}.json"
jq '.dashboard | del(.id, .version)' <<<"$response" >"$target"
echo "Wrote ${target#"${repo_root}"/}"

"${repo_root}/scripts/check.sh"
