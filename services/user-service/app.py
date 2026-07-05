"""
User Service
Owns user CRUD, backed by AWS RDS PostgreSQL.
"""
import os
import time
import logging

import psycopg2
from psycopg2 import pool
from flask import Flask, jsonify, request
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("user-service")

app = Flask(__name__)

DB_HOST = os.getenv("DB_HOST", "postgresql.production.svc.cluster.local")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "userservice")
DB_USER = os.getenv("DB_USER", "userservice_app")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")  # injected via k8s Secret, never hardcoded

REQUEST_COUNT = Counter("http_requests_total", "Total HTTP requests", ["method", "endpoint", "status_code", "version"])
REQUEST_LATENCY = Histogram("http_request_duration_seconds", "Request latency", ["endpoint"])
VERSION = os.getenv("APP_VERSION", "stable")

_pool = None


def get_pool():
    global _pool
    if _pool is None:
        _pool = psycopg2.pool.SimpleConnectionPool(
            1, 10, host=DB_HOST, port=DB_PORT, dbname=DB_NAME, user=DB_USER, password=DB_PASSWORD
        )
    return _pool


def init_db():
    conn = get_pool().getconn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT now()
                );
                """
            )
        conn.commit()
    finally:
        get_pool().putconn(conn)


@app.before_request
def _start_timer():
    request._start_time = time.time()


@app.after_request
def _record_metrics(response):
    elapsed = time.time() - getattr(request, "_start_time", time.time())
    REQUEST_LATENCY.labels(endpoint=request.path).observe(elapsed)
    REQUEST_COUNT.labels(method=request.method, endpoint=request.path, status_code=response.status_code, version=VERSION).inc()
    return response


@app.route("/health")
def health():
    return jsonify(status="ok"), 200


@app.route("/ready")
def ready():
    try:
        conn = get_pool().getconn()
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
        get_pool().putconn(conn)
        return jsonify(status="ok", db="reachable"), 200
    except Exception as exc:  # noqa: BLE001
        log.error("db readiness check failed: %s", exc)
        return jsonify(status="degraded", db="unreachable"), 503


@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.route("/users", methods=["GET"])
def list_users():
    conn = get_pool().getconn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, email, name, created_at FROM users ORDER BY id;")
            rows = cur.fetchall()
        return jsonify([
            {"id": r[0], "email": r[1], "name": r[2], "created_at": r[3].isoformat()} for r in rows
        ])
    finally:
        get_pool().putconn(conn)


@app.route("/users", methods=["POST"])
def create_user():
    data = request.get_json(force=True)
    email, name = data.get("email"), data.get("name")
    if not email or not name:
        return jsonify(error="email and name are required"), 400
    conn = get_pool().getconn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id;", (email, name)
            )
            new_id = cur.fetchone()[0]
        conn.commit()
        return jsonify(id=new_id, email=email, name=name), 201
    except psycopg2.errors.UniqueViolation:
        conn.rollback()
        return jsonify(error="email already exists"), 409
    finally:
        get_pool().putconn(conn)


@app.route("/users/<int:user_id>", methods=["GET"])
def get_user(user_id):
    conn = get_pool().getconn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, email, name, created_at FROM users WHERE id = %s;", (user_id,))
            row = cur.fetchone()
        if not row:
            return jsonify(error="not found"), 404
        return jsonify(id=row[0], email=row[1], name=row[2], created_at=row[3].isoformat())
    finally:
        get_pool().putconn(conn)


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5001)
