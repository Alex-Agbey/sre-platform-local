"""
API Gateway
Routes external traffic to user-service and payment-service.
Exposes /health, /ready and Prometheus /metrics.
"""
import os
import time
import logging

import requests
from flask import Flask, jsonify, request
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("api-gateway")

app = Flask(__name__)

USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service.production.svc.cluster.local:5001")
PAYMENT_SERVICE_URL = os.getenv("PAYMENT_SERVICE_URL", "http://payment-service.production.svc.cluster.local:5002")
REQUEST_TIMEOUT = float(os.getenv("UPSTREAM_TIMEOUT_SECONDS", "3"))

REQUEST_COUNT = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "endpoint", "status_code", "version"]
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds", "Request latency", ["endpoint"]
)

VERSION = os.getenv("APP_VERSION", "stable")


@app.before_request
def _start_timer():
    request._start_time = time.time()


@app.after_request
def _record_metrics(response):
    elapsed = time.time() - getattr(request, "_start_time", time.time())
    REQUEST_LATENCY.labels(endpoint=request.path).observe(elapsed)
    REQUEST_COUNT.labels(
        method=request.method,
        endpoint=request.path,
        status_code=response.status_code,
        version=VERSION,
    ).inc()
    return response


@app.route("/health")
def health():
    """Liveness probe: process is up."""
    return jsonify(status="ok"), 200


@app.route("/ready")
def ready():
    """Readiness probe: can we reach our two upstream dependencies?"""
    checks = {}
    ok = True
    for name, url in (("user-service", USER_SERVICE_URL), ("payment-service", PAYMENT_SERVICE_URL)):
        try:
            r = requests.get(f"{url}/health", timeout=1.5)
            checks[name] = r.status_code == 200
            ok = ok and checks[name]
        except requests.RequestException as exc:
            log.warning("readiness check failed for %s: %s", name, exc)
            checks[name] = False
            ok = False
    return jsonify(status="ok" if ok else "degraded", dependencies=checks), (200 if ok else 503)


@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.route("/api/users", defaults={"path": ""}, methods=["GET", "POST"])
@app.route("/api/users/<path:path>", methods=["GET", "POST", "PUT", "DELETE"])
def proxy_users(path):
    return _proxy(USER_SERVICE_URL, "users", path)


@app.route("/api/payments", defaults={"path": ""}, methods=["GET", "POST"])
@app.route("/api/payments/<path:path>", methods=["GET", "POST", "PUT", "DELETE"])
def proxy_payments(path):
    return _proxy(PAYMENT_SERVICE_URL, "payments", path)


def _proxy(base_url, prefix, path):
    upstream = f"{base_url}/{prefix}/{path}".rstrip("/")
    try:
        resp = requests.request(
            method=request.method,
            url=upstream,
            headers={k: v for k, v in request.headers if k.lower() != "host"},
            params=request.args,
            data=request.get_data(),
            timeout=REQUEST_TIMEOUT,
        )
        return (resp.content, resp.status_code, resp.headers.items())
    except requests.Timeout:
        log.error("upstream timeout: %s", upstream)
        return jsonify(error="upstream_timeout"), 504
    except requests.RequestException as exc:
        log.error("upstream error: %s -> %s", upstream, exc)
        return jsonify(error="upstream_unavailable"), 502


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
