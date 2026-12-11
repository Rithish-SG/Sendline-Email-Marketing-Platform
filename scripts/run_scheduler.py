"""Standalone CLI worker for processing scheduled campaigns and automation steps.

Usage:
    .venv/Scripts/python.exe scripts/run_scheduler.py
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app import create_app  # noqa: E402
from app.services.scheduler import run_due_jobs  # noqa: E402


def main() -> None:
    app = create_app()
    with app.app_context():
        run = run_due_jobs(trigger_source="cli_worker")
        print(
            f"Scheduler run #{run.id}: campaigns={run.campaigns_processed}, "
            f"sequences={run.sequence_steps_processed}, errors={run.errors_count} — {run.notes}"
        )


if __name__ == "__main__":
    main()
