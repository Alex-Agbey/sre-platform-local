#!/usr/bin/env python3
"""
Automated chaos suite runner.

Applies each ChaosEngine manifest in chaos/experiments/, waits for the
experiment to reach a terminal state, pulls the ChaosResult verdict, and
prints a pass/fail summary. Intended to run on a schedule (e.g. weekly via
GitHub Actions or a CronJob) against a non-prod-hours window, or on demand.

Usage:
    python3 chaos_runner.py --namespace sre-tools
    python3 chaos_runner.py --experiment payment-service-pod-delete
"""
import argparse
import glob
import subprocess
import sys
import time
import json
import os

EXPERIMENTS_DIR = os.path.join(os.path.dirname(__file__), "experiments")


def run(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"COMMAND FAILED: {' '.join(cmd)}\n{result.stderr}", file=sys.stderr)
    return result


def apply_experiment(path):
    print(f"Applying {path} ...")
    run(["kubectl", "apply", "-f", path])


def get_engine_name(path):
    result = run(["kubectl", "-o", "json", "-f", path, "--dry-run=client"])
    try:
        doc = json.loads(result.stdout)
        return doc["metadata"]["name"], doc["metadata"]["namespace"]
    except Exception:
        return None, None


def wait_for_result(name, namespace, timeout_seconds=600, poll_seconds=10):
    elapsed = 0
    while elapsed < timeout_seconds:
        result = run([
            "kubectl", "get", "chaosresult", f"{name}-pod-delete",
            "-n", namespace, "-o", "jsonpath={.status.experimentStatus.verdict}",
        ])
        verdict = result.stdout.strip()
        if verdict in ("Pass", "Fail"):
            return verdict
        time.sleep(poll_seconds)
        elapsed += poll_seconds
    return "Timeout"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--namespace", default="sre-tools")
    parser.add_argument("--experiment", default=None, help="Run only this experiment file (without .yaml)")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    manifests = sorted(glob.glob(os.path.join(EXPERIMENTS_DIR, "*.yaml")))
    if args.experiment:
        manifests = [m for m in manifests if args.experiment in m]

    if not manifests:
        print("No matching chaos experiment manifests found.")
        sys.exit(1)

    summary = {}
    for manifest in manifests:
        apply_experiment(manifest)
        name, namespace = get_engine_name(manifest)
        namespace = namespace or args.namespace
        if not name:
            summary[manifest] = "Unknown (failed to parse manifest)"
            continue
        verdict = wait_for_result(name, namespace, timeout_seconds=args.timeout)
        summary[manifest] = verdict
        print(f"  -> {name}: {verdict}")

    print("\n=== Chaos Suite Summary ===")
    failed = False
    for manifest, verdict in summary.items():
        print(f"{os.path.basename(manifest):40s} {verdict}")
        if verdict != "Pass":
            failed = True

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
