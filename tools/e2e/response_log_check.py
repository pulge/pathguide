"""Verifies server/Pathguide/ResponseSessionLogger.cs directly with the .NET SDK.

Compiles and runs tools/e2e/response_log_check against the exact ResponseSessionLogger.cs file
used by the Windows desktop server, proving:
- session uptime stays strictly separate from per-event response durations
- detection categories (Person, Vehicle, Hazard, Object, Stoplight, Clear) classify cleanly
- server-only timing boundaries (start -> end) are always stated honestly (never faking end-to-end)
- summary metrics (mean, median, p95, min, max), CSV export, clear behavior, and concurrency work

    python tools/e2e/response_log_check.py

Exit code 0 means every check passed. Standard library only.
"""

import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    dotnet = shutil.which("dotnet")
    if not dotnet:
        print("The .NET SDK was not found. Install it from dotnet.microsoft.com, then run this again.", file=sys.stderr)
        return 1

    proj = Path(__file__).with_name("response_log_check")
    run = subprocess.run([dotnet, "run", "--project", str(proj)], capture_output=True, text=True, timeout=300)
    lines = [ln for ln in run.stdout.splitlines() if ln.startswith(("PASS ", "FAIL "))]
    if not lines or "DONE" not in run.stdout:
        print("The C# response log check did not finish.", file=sys.stderr)
        print(run.stdout[-1200:], file=sys.stderr)
        print(run.stderr[-1200:], file=sys.stderr)
        return 1

    passed = 0
    failed = 0
    for ln in lines:
        print(ln)
        if ln.startswith("PASS "):
            passed += 1
        else:
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    return 0 if failed == 0 and run.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
