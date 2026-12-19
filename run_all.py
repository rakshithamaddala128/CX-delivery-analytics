"""Run the whole pipeline, in order, with one command.

    .venv\\Scripts\\python run_all.py

Stops at the first script that fails. New phases add their scripts to STEPS.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = [
    "src/01_load_to_db.py",
    "src/02_data_quality.py",
    "src/03_kpis.py",
    "src/04_late_impact.py",
    "src/05_root_cause.py",
    "src/06_what_if.py",
    "src/07_export_powerbi.py",
]


def main() -> int:
    for step in STEPS:
        print(f"\n===== {step} =====", flush=True)
        # A list of arguments (no shell=True), so paths are never shell-parsed.
        result = subprocess.run([sys.executable, str(ROOT / step)], cwd=ROOT)
        if result.returncode != 0:
            print(f"\nStopped: {step} failed (exit code {result.returncode}).")
            return result.returncode
    print("\nPipeline finished.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
