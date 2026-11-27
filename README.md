# ssp-ming-monitoring

Grafana dashboards for the SSP pet project. Git is their only source, so they survive `docker compose down` and
an EKS rebuild. The same JSON loads in both Grafanas:

- **Local:** the exchange's `docker-compose.yml` mounts `dashboards/` and `provisioning/`.
- **EKS:** Argo CD renders this repo as a Helm chart into ConfigMaps, and the Grafana sidecar loads them.

## Dashboards

All three sit in the Grafana folder `exchange`:

| uid | Title | Shows | Stacks |
|---|---|---|---|
| `exchange-overview` | Exchange overview | Auctions, fill, bidder outcomes and latency over time | local, kind, EKS |
| `exchange-request-path` | Exchange request path | The request path as boxes and arrows with live numbers (Canvas): clients, gateway, exchange, bidders, MongoDB | local, kind, EKS |
| `app-memory` | App memory vs limit | JVM heap against the container's memory use and limit, per pod | EKS only (cAdvisor, kube-state-metrics) |

## Change a dashboard

These commands run from this folder: edit and save in the local Grafana (http://localhost:3000), then pull and commit.

```bash
scripts/pull.sh exchange-overview
```

```
Wrote dashboards/exchange/exchange-overview.json
OK: 3 dashboard(s).
```

See `CLAUDE.md` for the rules and the cluster side.
