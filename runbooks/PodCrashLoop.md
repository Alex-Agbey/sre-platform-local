# Runbook: Pod Crash Loop

**Triggered by:** `PodCrashLooping` — a container in `production` restarted more than 3 times in 15 minutes.

## 1. Identify the pod and container
```
kubectl get pods -n production | grep -v Running
kubectl describe pod <pod-name> -n production
```
Look at `Last State: Terminated` → `Reason` and `Exit Code`:
- `OOMKilled` → memory limit too low, or too many services fighting for your laptop's RAM.
- `Error` with non-zero exit → application-level crash, check logs.
- `Exit Code 0` but still restarting → liveness probe misconfiguration.

## 2. Pull logs
```
kubectl logs <pod-name> -n production --previous
```
(`--previous` gets the logs from the crashed container, not the new restart.)

## 3. Common causes and fixes
| Symptom | Likely cause | Fix |
|---|---|---|
| `OOMKilled` | Memory limit too low, or Docker Desktop's memory allocation is too small for the whole stack | Raise `resources.limits.memory` in the service's `deployment.yaml`; also check Docker Desktop → Settings → Resources — kind needs at least ~4GB free |
| Postgres/Redis connection errors in logs | Chart not fully ready yet, or wrong service DNS name | Verify `kubectl get svc -n production` shows `postgresql` and `redis-master`; confirm env vars in the deployment match those exact names |
| Liveness probe failing immediately after start | App needs more startup time | Increase `initialDelaySeconds` on the `livenessProbe` |
| Crashes only under load | Unhandled exception in a code path | Check Loki logs (via Grafana's Explore tab) for stack traces around the crash time; file a bug |

## 4. Immediate mitigation
- If a bad image was just deployed, roll back:
  ```
  kubectl rollout undo deployment/<service> -n production
  ```
- If it's a resource limit issue and a fix isn't ready yet, temporarily raise limits and re-apply the manifest as a stopgap, or free up Docker Desktop resources.

## 5. After mitigation
- Confirm `kube_pod_container_status_restarts_total` has stopped increasing for the affected pod.
- Root-cause and fix in code/manifest before closing out a page-level incident — a `kubectl rollout undo` alone is not a permanent fix.
