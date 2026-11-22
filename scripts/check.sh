#!/usr/bin/env bash
# Lint every dashboards/<folder>/*.json. Run before each commit; scripts/pull.sh runs it too.
#
# Each rule protects "the same JSON works in the local and the EKS Grafana":
#   - valid JSON, with a uid of at most 40 characters, unique across the repo
#   - the file is named <uid>.json, so a uid change shows up as a rename
#   - no `__inputs`: that is "Export for sharing externally", whose ${DS_...} placeholders no Grafana fills in
#   - every datasource uid is `VictoriaMetrics` (the uid both Grafanas share), a ${variable}, or Grafana's own
#   - folders are lowercase-dash names (a folder name becomes a directory and part of a ConfigMap name)
set -euo pipefail

repo_root=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo_root"

shared_datasource_uid=VictoriaMetrics
failures=0
seen_uids=""

fail() {
  echo "FAIL $1: $2" >&2
  failures=$((failures + 1))
}

shopt -s nullglob
files=(dashboards/*/*.json)
if [[ ${#files[@]} -eq 0 ]]; then
  echo "No dashboards found under dashboards/<folder>/." >&2
  exit 1
fi

for file in "${files[@]}"; do
  folder=$(basename "$(dirname "$file")")
  if [[ ! "$folder" =~ ^[a-z0-9-]+$ ]]; then
    fail "$file" "folder '$folder' must be lowercase letters, digits and dashes"
  fi
  if ! jq empty "$file" 2>/dev/null; then
    fail "$file" "not valid JSON"
    continue
  fi
  uid=$(jq -r '.uid // empty' "$file")
  if [[ -z "$uid" ]]; then
    fail "$file" "no uid"
    continue
  fi
  if [[ ${#uid} -gt 40 ]]; then
    fail "$file" "uid '$uid' is longer than 40 characters"
  fi
  if [[ "$(basename "$file" .json)" != "$uid" ]]; then
    fail "$file" "file name must be ${uid}.json"
  fi
  if grep -qx "$uid" <<<"$seen_uids"; then
    fail "$file" "uid '$uid' is used by another dashboard"
  fi
  seen_uids+="${uid}"$'\n'
  if jq -e 'has("__inputs")' "$file" >/dev/null; then
    fail "$file" "exported 'for sharing externally'; export without that option, or use scripts/pull.sh"
  fi
  bad_uids=$(jq -r --arg shared "$shared_datasource_uid" '
      [.. | objects | select(has("datasource")) | .datasource | objects | .uid // empty]
      | unique | map(select(. != $shared and (startswith("$") | not)
                           and . != "grafana" and . != "-- Grafana --" and . != "-- Mixed --"
                           and . != "-- Dashboard --")) | join(", ")' "$file")
  if [[ -n "$bad_uids" ]]; then
    fail "$file" "datasource uid(s) [$bad_uids]; use '$shared_datasource_uid'"
  fi
done

if [[ $failures -gt 0 ]]; then
  echo "${failures} problem(s) in ${#files[@]} dashboard(s)." >&2
  exit 1
fi
echo "OK: ${#files[@]} dashboard(s)."
