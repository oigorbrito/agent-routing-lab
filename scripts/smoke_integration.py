#!/usr/bin/env python3
"""Single command for the offline end-to-end smoke test. See docs/SMOKE-TESTING.md.

    python scripts/smoke_integration.py [--report report.json] [--only SCENARIO]

Runs against a local simulator on 127.0.0.1 only. No network beyond loopback,
no credential and no paid API is used.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from simulation.smoke import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
