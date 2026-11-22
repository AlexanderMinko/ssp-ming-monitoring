# ssp-ming-monitoring

Grafana dashboards for the SSP pet project. Git is their only source, so they survive `docker compose down` and
an EKS rebuild. The same JSON loads in both Grafanas:

- **Local:** the exchange's `docker-compose.yml` mounts `dashboards/` and `provisioning/`.
- **EKS:** Argo CD renders this repo as a Helm chart into ConfigMaps, and the Grafana sidecar loads them.

## Change a dashboard

These commands run from this folder: edit and save in the local Grafana (http://localhost:3000), then pull and commit.

```bash
scripts/pull.sh exchange-overview
```

```
Wrote dashboards/exchange/exchange-overview.json
OK: 1 dashboard(s).
```

See `CLAUDE.md` for the rules and the cluster side.
