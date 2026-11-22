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
```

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
