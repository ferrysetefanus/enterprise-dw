#!/usr/bin/env python3
"""Run every available module verifier in solution mode and aggregate results."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    verifiers = sorted((ROOT / "modules").glob("m*/verify.py"))
    if not verifiers:
        print("[INFO] No module verifiers found under modules/*/verify.py")
        return 0

    failures: list[str] = []
    for verifier in verifiers:
        module = verifier.parent.name
        print("=" * 78)
        print(f"Running {module} verifier: {verifier.relative_to(ROOT)}")
        print("=" * 78)
        result = subprocess.run(
            [sys.executable, str(verifier), "--mode", "solution"],
            cwd=ROOT,
        )
        if result.returncode != 0:
            failures.append(module)

    print("=" * 78)
    print(f"Verifier summary: {len(verifiers) - len(failures)}/{len(verifiers)} modules passed")
    if failures:
        print("Failed modules: " + ", ".join(failures))
        return 1
    print("All available module verifiers passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
