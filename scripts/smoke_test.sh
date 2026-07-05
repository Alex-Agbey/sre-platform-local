#!/usr/bin/env bash
# Fast sanity check after a deploy: all three services healthy and reachable
# through the gateway. Used in CI right after `terraform apply` + manifest apply.
set -euo pipefail

BASE_URL="${1:-http://localhost:8080}"

check() {
  local name="$1" url="$2"
  code=$(curl -s -o /dev/null -w "%{http_code}" "$url")
  if [ "$code" != "200" ]; then
    echo "FAIL: $name ($url) returned $code"
    exit 1
  fi
  echo "OK: $name"
}

check "api-gateway health"   "$BASE_URL/health"
check "api-gateway ready"    "$BASE_URL/ready"
check "users proxy"          "$BASE_URL/api/users"

echo "Smoke test passed."
