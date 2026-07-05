# Runbook: High Latency (p95 SLO Breach)

**Triggered by:** `LatencySLOBreach` — fewer than 95% of requests completing under 300ms for 10+ minutes.

## 1. Confirm the alert
- Grafana → "Service Overview" → check `slo:latency_p95:5m` for the `endpoint` named in the alert.
- Compare against `slo:latency_target_met_ratio:rate5m` to see how far below the 95% target we are.

## 2. Narrow down where the latency is introduced
- **api-gateway high, upstreams normal:** likely gateway-side (proxy overhead, connection pool exhaustion). Check `api-gateway` pod CPU/memory: `kubectl top pods -n production`.
- **user-service or payment-service high:** check the in-cluster dependency:
  - user-service → Postgres: `kubectl exec -n production <postgresql-pod> -- pg_stat_activity` or check `kubectl top pod` for the postgresql pod.
  - payment-service → Redis: `kubectl exec -n production <redis-pod> -- redis-cli --stat`.
- **All services elevated simultaneously:** likely node-level (check `kubectl top nodes` — remember a kind cluster is sharing your laptop's CPU/RAM with everything else running) or a noisy chaos experiment left running:
  ```
  kubectl get chaosengine -n sre-tools
  ```

## 3. Mitigate
- If CPU-bound and HPA hasn't caught up yet:
  ```
  kubectl get hpa -n production
  kubectl top pods -n production
  ```
  Consider a temporary manual scale while HPA settles:
  ```
  kubectl scale deployment/<service> -n production --replicas=<higher-number>
  ```
- If a specific dependency is slow, check whether it's simply resource-starved (Postgres/Redis get modest requests/limits by default in `terraform/main.tf` — raise them if your machine has headroom).
- If caused by a recent deploy, roll back per `HighErrorRate.md` step 3.

## 4. After mitigation
- Confirm p95 latency is back under 300ms for 15+ minutes before closing.
- If root cause was a resource limit (CPU/memory), open a ticket to right-size `resources.requests/limits` in the relevant `deployment.yaml` or Helm values.
