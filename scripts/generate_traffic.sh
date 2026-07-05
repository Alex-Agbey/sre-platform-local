#!/usr/bin/env bash
# Generates synthetic traffic against the api-gateway Ingress so Prometheus
# has real request-rate/error-rate data to evaluate during the canary SLO
# validation window (there's no real user traffic on a local/CI cluster).
#
# Usage:
#   ./scripts/generate_traffic.sh [duration_seconds] [base_url]
#
# Requires: curl

set -euo pipefail

DURATION="${1:-600}"
BASE_URL="${2:-http://localhost:8080}"
END=$((SECONDS + DURATION))
REQUESTS=0
ERRORS=0

echo "Generating traffic against $BASE_URL for ${DURATION}s..."

while [ $SECONDS -lt $END ]; do
  # Mix of reads and writes across both services behind the gateway
  code=$(curl -s -o /dev/null -w "%{http_code}" "$BASE_URL/api/users" || echo "000")
  REQUESTS=$((REQUESTS + 1))
  [ "$code" -ge 500 ] 2>/dev/null && ERRORS=$((ERRORS + 1))

  code=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE_URL/api/payments" \
    -H "Content-Type: application/json" \
    -d "{\"amount\": 10.00, \"user_id\": 1}" || echo "000")
  REQUESTS=$((REQUESTS + 1))
  [ "$code" -ge 500 ] 2>/dev/null && ERRORS=$((ERRORS + 1))

  sleep 0.2
done

echo "Done. Sent $REQUESTS requests, $ERRORS returned 5xx."
