# SRE Platform (Local / AWS-Free Edition)

A 3-service application (API Gateway, User Service, Payment Service) deployed
on a local Kubernetes cluster with a full SRE practice stack: observability,
SLOs, alerting, canary deployments with automated rollback, autoscaling, and
chaos testing — **no cloud account, no AWS bill.**

This is the AWS-free sibling of `sre-platform-eks`. Same SRE substance
(SLOs, canary + auto-rollback, chaos engineering, runbooks), different
infrastructure target: `kind` instead of EKS, in-cluster Postgres/Redis
instead of RDS/ElastiCache, GHCR instead of ECR.

## Architecture

```
kind cluster "sre-platform" (1 control-plane + 2 workers, all in Docker)
├── Namespaces
│   ├── production   ← api-gateway, user-service, payment-service (+ canary), Postgres, Redis
│   ├── monitoring    ← Prometheus, Grafana, Loki, Alertmanager
│   └── sre-tools     ← LitmusChaos
├── Ingress: NGINX Ingress Controller → api-gateway → internal routing
│   (reachable at http://localhost:8080 via kind's port mapping)
└── Data layer (in-cluster, via Bitnami Helm charts)
    ├── PostgreSQL   (user-service)
    └── Redis         (payment-service session/idempotency cache)
```

| Service | Port | Replicas | HPA range |
|---|---|---|---|
| api-gateway | 8080 | 3 | 3–20 |
| user-service | 5001 | 2 | 2–10 |
| payment-service | 5002 | 3 (+1 canary) | 3–15 |

## What's different from the AWS version — and why it's still worth showing

| AWS version | This version | Why the swap is fine |
|---|---|---|
| EKS | `kind` (Kubernetes-in-Docker) | Same Kubernetes API, same manifests apply unchanged |
| RDS PostgreSQL | Bitnami `postgresql` Helm chart, in-cluster | Same Postgres, same driver code in `user-service` |
| ElastiCache Redis | Bitnami `redis` Helm chart, in-cluster | Same Redis protocol, same client code in `payment-service` |
| ECR | GitHub Container Registry (`ghcr.io`) | Free, and auth is just `GITHUB_TOKEN` — no OIDC role needed |
| AWS ALB Ingress | NGINX Ingress Controller | Same Ingress resource type, different controller |
| Terraform `aws` provider | Terraform `kind` + `helm` + `kubernetes` providers | Still real IaC — the cluster and every workload is Terraform-managed |

The SLOs, the canary-then-SLO-gate pipeline, the burn-rate alerts, the chaos
experiments, and the runbooks are **identical** to the AWS version — none of
that logic is cloud-specific.

**Trade-off, stated plainly:** this version doesn't demonstrate AWS-specific
skills (VPC design, IAM, RDS operations). If a role specifically wants AWS
experience, keep `sre-platform-eks` as the primary portfolio piece and use
this one to show the SRE practices run and are reviewable by anyone — a
recruiter can `git clone` and have the whole stack up in under 5 minutes,
free.

## Repository layout

```
sre-platform-local/
├── README.md
├── Makefile               # make up / make deploy / make chaos / make down
├── terraform/              # kind cluster, ingress-nginx, Postgres, Redis, Prometheus/Grafana/Loki
├── services/
│   ├── api-gateway/        # Flask reverse proxy + Dockerfile + k8s manifests
│   ├── user-service/       # Flask + Postgres + Dockerfile + k8s manifests
│   └── payment-service/    # Flask + Redis + Dockerfile + k8s manifests (stable + canary)
├── slo/                    # Prometheus recording rules + multi-window burn-rate alerts
├── chaos/                  # LitmusChaos experiments + automated chaos_runner.py
├── scripts/                # generate_traffic.sh, smoke_test.sh
├── runbooks/                # HighErrorRate, HighLatency, PodCrashLoop
└── .github/workflows/       # sre-deploy.yml (fully self-contained canary+SLO gate), build-images.yml, terraform-validate.yml
```

## Prerequisites

- Docker Desktop (or Docker Engine) running, with at least ~4GB RAM free
- `kubectl`, `terraform` (>= 1.6), `helm` — install via your package manager
- `kind` is NOT required as a separate CLI — Terraform's `kind` provider
  manages the cluster directly

## Running it locally

```bash
git clone https://github.com/Alex-Agbey/sre-platform-local.git
cd sre-platform-local

make up       # creates the kind cluster + ingress-nginx + Postgres + Redis + Prometheus/Grafana/Loki
make deploy   # applies the three microservices
make smoke-test
```

The app is now reachable at `http://localhost:8080`. Try:
```bash
curl http://localhost:8080/health
curl -X POST http://localhost:8080/api/payments -H "Content-Type: application/json" -d '{"amount": 25, "user_id": 1}'
```

View dashboards:
```bash
make port-forward-grafana      # http://localhost:3000, admin/admin
make port-forward-prometheus   # http://localhost:9090
```

Run the chaos suite:
```bash
# Requires LitmusChaos installed in sre-tools namespace — see chaos/experiments/
make chaos
```

Tear everything down:
```bash
make down
```

## CI/CD — runs with zero setup

Fork this repo and push to `main`; both workflows run with no secrets to
configure beyond the `GITHUB_TOKEN` GitHub provides automatically:

- **`build-images.yml`** — builds and Trivy-scans all three service images, pushes to `ghcr.io/<your-username>/<service>`.
- **`sre-deploy.yml`** — the full show: builds payment-service, stands up a real kind cluster on the runner, deploys the stack, deploys the canary, generates synthetic traffic, queries live Prometheus metrics for the canary's error rate, and promotes or auto-rolls-back — then tears the cluster down. Open the Actions tab and watch it happen end to end.
- **`terraform-validate.yml`** — `fmt`/`validate` on every PR touching `terraform/`.

## SLOs

Unchanged from the AWS version — see `slo/slo-definitions.yaml` and
`slo/alert_rules.yml`:

| SLO | Target | Window | Alerting |
|---|---|---|---|
| Availability | 99.5% non-5xx responses | 30d | Fast burn (page) + slow burn (ticket) |
| Latency | 95% of requests < 300ms | 30d | Page if breached 10m+ |
| Canary safety | error rate < 1% AND < 2x stable's rate | 5m rolling | Auto-rollback trigger |

## A note on realism

This is intentionally a portfolio/demo setup, not a production hardening
guide: Redis auth is disabled, Grafana uses a default password, and there's
no autoscaling of the underlying nodes (kind doesn't do that — the HPA will
scale pods, but if your laptop's Docker allocation is maxed out, that's the
real ceiling). All of this is called out inline in the relevant files so it
reads as a deliberate, understood trade-off rather than an oversight.
