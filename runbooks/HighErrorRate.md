# Runbook: High Error Rate

**Triggered by:** `AvailabilitySLOFastBurn`, `AvailabilitySLOSlowBurn`, `CanaryErrorRateHigh`

## 1. Confirm the alert
- Port-forward Grafana: `kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80`, open `http://localhost:3000` (admin/admin) → SRE folder → "Service Overview".
- Check `slo:availability_ratio:rate5m` for the affected `endpoint`.
- Confirm whether the spike is isolated to `version="canary"` or affects `stable` too.

## 2. Triage
| Question | Where to look |
|---|---|
| Did a deploy just happen? | `kubectl rollout history deployment/<svc> -n production` |
| Is one pod bad or all pods? | Grafana panel split by `pod` label |
| Is Postgres or Redis down? | `kubectl get pods -n production -l app.kubernetes.io/name=postgresql` / `...=redis`; check `/ready` on dependent services |
| Is it canary-only? | `CanaryErrorRateHigh` alert fires specifically for this |

## 3. Mitigate
- **If canary-only:** the CI/CD pipeline's `validate-slo` job should auto-rollback via `rollback-on-failure`. If it hasn't (e.g. manual deploy), roll back manually:
  ```
  kubectl rollout undo deployment/payment-service-canary -n production
  ```
- **If stable is affected and a recent deploy is the cause:**
  ```
  kubectl rollout undo deployment/<service> -n production
  kubectl rollout status deployment/<service> -n production
  ```
- **If Postgres or Redis pods are crashing:** `kubectl logs -n production <pod> --previous`, and check PVC status (`kubectl get pvc -n production`) — a full disk is the most common local cause.
- **If it's load-related:** confirm the HPA is scaling (`kubectl get hpa -n production`); if maxed out, temporarily raise `maxReplicas` in the relevant `hpa.yaml` and re-apply. Remember kind doesn't autoscale *nodes*, only pods — if all nodes are saturated, add a worker node in `terraform/main.tf` (`worker_node_count`) and re-apply.

## 4. Communicate
- Post an update in your team channel with: affected service, user impact, current mitigation step, ETA if known.

## 5. After mitigation
- Confirm `slo:availability_ratio:rate5m` has returned above target for at least 15 minutes before closing.
- File a follow-up ticket for root cause if this was a page (fast burn) rather than a known/expected blip.
- Update this runbook if the mitigation steps above didn't match what actually worked.
