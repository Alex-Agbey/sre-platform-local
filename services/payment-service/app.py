"""
Payment Service
Processes payments, uses Redis (ElastiCache) for idempotency/session cache.
Carries a `version` label (stable|canary) so Prometheus can slice error-rate
by version for the canary SLO gate in the CI/CD pipeline.
"""
import os
import time
import uuid
import logging

import redis
from flask import Flask, jsonify, request
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("payment-service")

app = Flask(__name__)

REDIS_HOST = os.getenv("REDIS_HOST", "redis-master.production.svc.cluster.local")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
VERSION = os.getenv("APP_VERSION", "stable")  # "stable" or "canary" — set via k8s env

REQUEST_COUNT = Counter("http_requests_total", "Total HTTP requests", ["method", "endpoint", "status_code", "version"])
REQUEST_LATENCY = Histogram("http_request_duration_seconds", "Request latency", ["endpoint", "version"])

_redis_client = None


def get_redis():
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True, socket_timeout=2)
    return _redis_client


@app.before_request
def _start_timer():
    request._start_time = time.time()


@app.after_request
def _record_metrics(response):
    elapsed = time.time() - getattr(request, "_start_time", time.time())
    REQUEST_LATENCY.labels(endpoint=request.path, version=VERSION).observe(elapsed)
    REQUEST_COUNT.labels(method=request.method, endpoint=request.path, status_code=response.status_code, version=VERSION).inc()
    return response


@app.route("/health")
def health():
    return jsonify(status="ok", version=VERSION), 200


@app.route("/ready")
def ready():
    try:
        get_redis().ping()
        return jsonify(status="ok", redis="reachable"), 200
    except redis.RedisError as exc:
        log.error("redis readiness check failed: %s", exc)
        return jsonify(status="degraded", redis="unreachable"), 503


@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.route("/payments", methods=["POST"])
def create_payment():
    data = request.get_json(force=True)
    amount = data.get("amount")
    user_id = data.get("user_id")
    idempotency_key = request.headers.get("Idempotency-Key", str(uuid.uuid4()))

    if amount is None or user_id is None:
        return jsonify(error="amount and user_id are required"), 400

    r = get_redis()
    cache_key = f"payment:idempotency:{idempotency_key}"
    existing = r.get(cache_key)
    if existing:
        return jsonify(status="duplicate_ignored", payment_id=existing), 200

    # Simulate payment processing
    payment_id = str(uuid.uuid4())
    r.setex(cache_key, 86400, payment_id)  # 24h idempotency window

    log.info("processed payment %s for user %s amount %s (version=%s)", payment_id, user_id, amount, VERSION)
    return jsonify(status="succeeded", payment_id=payment_id, version=VERSION), 201


@app.route("/payments/<payment_id>", methods=["GET"])
def get_payment(payment_id):
    r = get_redis()
    found = any(r.get(k) == payment_id for k in r.keys("payment:idempotency:*"))
    if not found:
        return jsonify(error="not found"), 404
    return jsonify(payment_id=payment_id, status="succeeded")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5002)
