"""Run 01 (Bloco 2): preflight the provider key limit, then run the harness exactly once.

Run from the operator's own terminal, in the session where ARL_PROVIDER_API_KEY is set:
    D:\\arl_venv_lre\\Scripts\\python.exe D:\\arl_bloco2\\run-01\\run_once.py

It never prints the key and never retries. It refuses to call the model unless the
key's limit is confirmed by a read-only GET /api/v1/key at or below the authorized cap.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

AUTH_REF = "AUTH-BLOCO2-RUN01-2026-12-04"
CAP_USD = 0.01
KEY_ENV = "ARL_PROVIDER_API_KEY"
CONFIG = Path(r"D:\arl_bloco2\run-01\config.json")
REPO = Path(r"D:\projetos\arl")
EVIDENCE = Path(r"D:\arl_evidence\bloco2\run-01")
KEY_ENDPOINT = "https://openrouter.ai/api/v1/key"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find_key(obj, name):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == name:
                return v
            found = find_key(v, name)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = find_key(item, name)
            if found is not None:
                return found
    return None


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    record = {"auth_reference": AUTH_REF, "started_utc": stamp, "cap_usd": CAP_USD,
              "config_sha256": sha256(CONFIG)}

    key = os.environ.get(KEY_ENV, "")
    if not key.strip():
        print(f"REFUSED: {KEY_ENV} is not set in this terminal. Nothing was sent.")
        return 2

    # 1. Read-only key-limit check (no inference, no token spend).
    request = urllib.request.Request(KEY_ENDPOINT, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - report type only, never the key
        print(f"REFUSED: key-limit check failed ({type(exc).__name__}). Nothing was sent.")
        return 2
    limit = find_key(payload, "limit")
    remaining = find_key(payload, "limit_remaining")
    record["key_limit_check"] = {"label": find_key(payload, "label"), "limit": limit,
                                  "limit_remaining": remaining, "usage": find_key(payload, "usage")}
    ok = (isinstance(limit, (int, float)) and 0 < float(limit) <= CAP_USD
          and isinstance(remaining, (int, float)) and float(remaining) <= CAP_USD)
    (EVIDENCE / f"{stamp}-key-limit-check.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    if not ok:
        print(f"REFUSED: provider key limit not confirmed at or below ${CAP_USD} "
              f"(limit={limit}, limit_remaining={remaining}). Nothing was sent.")
        return 2
    print(f"key limit confirmed: limit={limit} USD, limit_remaining={remaining} USD")

    # 2. Single harness run through the real CLI. No retry on any outcome.
    env = dict(os.environ)
    # Authorized settings, set here so the run never depends on which file was dot-sourced.
    # Identical to env.ps1. The key stays in the inherited environment only.
    env.update({
        "ROUTING_LIVE_ENABLED": "true",
        "ROUTING_PROVIDER": "openai-compatible-chat-completions",
        "ROUTING_API_KEY_ENV": KEY_ENV,
        "ROUTING_MAX_COST_USD": "0.01",
        "ROUTING_MAX_CALLS": "1",
        "ROUTING_TOTAL_MAX_COST_USD": "0.01",
        "ROUTING_TOTAL_MAX_CALLS": "1",
        "ROUTING_REQUEST_TIMEOUT_SECONDS": "60",
    })
    env["PYTHONPATH"] = f"{REPO};{REPO / 'upstream' / 'llm-routing-engine'}"
    env["ARL_OPERATIONAL_CONFIG"] = str(CONFIG)
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "run_harness.py"),
         "--factory", "deployment.operational_factory:build_run"],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600,
    )
    elapsed = time.monotonic() - started
    (EVIDENCE / f"{stamp}-stdout.json").write_text(result.stdout, encoding="utf-8")
    (EVIDENCE / f"{stamp}-stderr.txt").write_text(result.stderr, encoding="utf-8")
    record.update({"harness_exit": result.returncode, "wall_seconds": round(elapsed, 3),
                   "stdout_sha256": hashlib.sha256(result.stdout.encode()).hexdigest()})
    (EVIDENCE / f"{stamp}-record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"harness exit={result.returncode}; evidence in {EVIDENCE}")
    print(result.stdout[-3000:])
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
