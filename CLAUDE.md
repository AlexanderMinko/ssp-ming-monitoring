# ssp-ming-monitoring — Grafana dashboards as code (read this first)

Part of the SSP pet project. Read the umbrella `../CLAUDE.md` first for the other repos and workspace rules.
**Working mode: peer** for dashboards and PromQL. **Teach** for the Kubernetes and Argo side, as in the helm
and terraform repos.

## Why this repo exists

Neither Grafana keeps anything: the local Compose Grafana has no volume, and the EKS Grafana has no persistence
and dies with every cluster destroy. So **git is the only source of dashboards** (decided 22/11/2026). A dashboard
that is not committed here is gone after the next `docker compose down` or `terraform destroy`.

A minimal take on Start.io's `start-monitoring`: no recording rules, no alerts, no generator, no operator CRs.
Just JSON, one ConfigMap template, and two scripts.

## Layout

```
dashboards/<folder>/<uid>.json     the dashboards; <folder> becomes the Grafana folder
templates/dashboards.yaml          Helm: one ConfigMap per dashboard (EKS)
Chart.yaml, values.yaml            the chart is the repo root; .helmignore keeps the rest out
provisioning/datasources/          local Compose only: the VictoriaMetrics datasource
provisioning/dashboards/           local Compose only: the file provider that loads dashboards/
scripts/pull.sh <uid> [folder]     Grafana → dashboards/<folder>/<uid>.json, then runs check.sh
scripts/check.sh                   lint: uid, file name, datasource uid, no "export externally"
scripts/build_request_path.py      generates dashboards/exchange/exchange-request-path.json; --check finds drift
```

## Dashboards

| File | What it shows | Stacks |
|---|---|---|
| `dashboards/exchange/exchange-overview.json` | Auctions, fill, bidder outcomes and latency over time | local, kind, EKS |
| `dashboards/exchange/exchange-request-path.json` | One Canvas panel (27/11/2026): clients → gateway → exchange → bidders, MongoDB under both apps, live numbers per box | local, kind, EKS |
| `dashboards/exchange/app-memory.json` | JVM heap against the container's working set and limit, per pod | EKS only: cAdvisor and kube-state-metrics |

**Writing a dashboard for every stack:** filter on `job` only (`exchange`, `bidders`). The laptop's series have no
`pod` or `namespace` label, and the laptop has no cAdvisor or kube-state-metrics. Use the apps' own Micrometer
metrics instead (`process_cpu_usage`, `jvm_memory_used_bytes`, `up`).

### `exchange-request-path` (Canvas)

- **The JSON is generated.** `scripts/build_request_path.py` is its source: change the layout or a query there,
  then run it. Don't edit this dashboard in the UI or with `pull.sh`: the next run of the script overwrites that edit.
  `python3 scripts/build_request_path.py --check` fails when the JSON and the script differ.
  Why a script: 66 elements share pixel coordinates, and every query needs the same n/a sentinel.
- **Each element binds to a field by name.** Every query is instant, and its legend is the field name
  (`exchange rps`, `{{bidder}} timeout`). Renaming a legend breaks the element that shows it.
- **A missing field shows "Field not found", not `noValue`.** So every query ends in `or vector(-1)`. The
  per-bidder queries end in one `label_replace(vector(-1), "bidder", "<name>", "", "")` per bidder. A value
  mapping shows `-1` as "n/a". This works because every real value is >= 0.
- **Lazy counters** (`exchange_nobid_total`, `exchange_reject_total`) don't exist before the first no-bid or
  reject. They read `(… or vector(0)) and on() (count(up{job="exchange"} == 1) > 0)`: 0 while the exchange runs,
  n/a while it is down.
- **The answer split comes from the exchange's counters** (`exchange_wins_total`, `exchange_nobid_total`,
  `exchange_reject_total`), not from HTTP status. Rejects are answered 204 or 400 too.
- **The bidder rows are hard-coded** `alpha`, `beta`, `gamma`: Canvas has no repeating rows. A new bidder needs
  three more elements and a third `label_replace` in each per-bidder query.
- **The layout is fixed, about 1,520 × 600 px.** On a narrower screen the right side is clipped. Arrows carry no
  text, so the numbers on them are separate value elements placed over the arrows.
- **Thresholds:** p99 amber from 250 ms and red from 350 ms (the auction deadlines). Timeout share amber from 5 %
  and red from 20 %.

## How a dashboard reaches each Grafana

| Grafana | How it loads `dashboards/` | UI edits |
|---|---|---|
| Local Compose (`ssp-ming-exchange/docker-compose.yml`, `:3000`) | Bind mount + file provider `provisioning/dashboards/ssp-ming.yml`; a changed file shows within 10 s | Allowed. Lost on container recreate unless pulled |
| EKS (`vm-grafana`, `monitoring`) | Argo CD app `grafana-dashboards` (helm repo `argocd/apps/`) renders the chart → ConfigMaps labelled `grafana_dashboard=1`, annotated `grafana_folder` → the Grafana sidecar copies them to files | Read-only. The repo is the only way in |

The sidecar's folder support (`folderAnnotation`, `foldersFromFilesStructure`) is set in
`ssp-ming-exchange-terraform/platform/06-monitoring.tf`. The label and annotation names there and in
`templates/dashboards.yaml` must match.

## Workflow

- **Edit:** change the dashboard in the local Grafana and save it.
- **Pull:** run `scripts/pull.sh <uid>`. The uid is in the dashboard URL: `/d/<uid>/...`.
- **New dashboard:** create it in a folder, or pass the folder: `scripts/pull.sh <uid> exchange`. Give it a readable uid in
  Settings → JSON Model before the first pull. The uid is the file name and is shared by both Grafanas.
- **Commit and push.** Argo CD syncs the cluster. Locally the file is already live.

## Rules (`scripts/check.sh` enforces them)

- **Datasource uid `VictoriaMetrics`** in every panel and target. This is the uid the `victoria-metrics-k8s-stack`
  chart creates on EKS. The local datasource uses the same uid (changed from `victoriametrics` on 22/11/2026).
  Another uid works in one Grafana and shows "datasource not found" in the other.
- **Never use "Export → Export for sharing externally".** It replaces uids with `${DS_...}` inputs that only the
  import dialog fills in. Use `pull.sh` or a plain export.
- **One uid per file, and the file name is the uid.** Folder names: lowercase letters, digits and dashes.
- **No `id` or `version`.** `pull.sh` strips them. They change on every save and are meaningless across Grafanas.
- **Metric names come from `ssp-ming-exchange/METRICS.md` and `ssp-ming-bidders/METRICS.md`.** When a metric is
  renamed there, grep the dashboards here.

## Gotchas

- **The chart's ConfigMaps go to `monitoring`.** The sidecar only watches its own namespace (chart default).
- **The Argo app uses `ServerSideApply=true`.** A client-side apply keeps a copy of the whole ConfigMap in an annotation,
  which is capped at 256 KiB. A ConfigMap itself is capped at 1 MiB, which is why there is one per dashboard.
- **Deleting a file removes the dashboard from EKS** (`prune: true`). In the local Grafana, the file provider deletes it
  too, but a UI-only copy saved under another uid stays until the container is recreated.

## Conventions

- **Git:** run `git -C ssp-ming-monitoring ...` from the workspace. The user commits and pushes.
- **No secrets.** `pull.sh` reads `GRAFANA_TOKEN` from the environment for a non-local Grafana and never writes it anywhere.
- **Dates and units:** dates DD/MM/YYYY, metric units.
