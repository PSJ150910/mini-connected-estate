"""ONE COMMAND to rebuild the whole database from the raw data.

Run with:  uv run python src/rebuild.py
"""

import subprocess
import sys

STEPS = [
    "build_register.py",  # 1. golden list from the BIM model
    "match_ids.py",  # 2. messy names -> official IDs
    "load_database.py",  # 3. ETL into data/twin.db
    "score_matching.py",  # 4. mark the matching against the answer key
    "audit.py",  # 5. start the audit log (Module 3)
    "quality_report.py",  # 6. data trust checks and scores (Module 3)
    "make_brick.py",  # 7. Brick model: which AHU feeds which room (used by root cause)
    "baselines.py",  # 8. what "normal" looks like (Module 5)
    "detect_history.py",  # 9. early warning rules over the history (Module 5)
    "load_compliance.py",  # 10. certificates read from the PDFs (Module 6)
    "compliance_report.py",  # 11. register, matrix and expiry list (Module 6)
    "handover_report.py",  # 12. BIM-to-FM handover check of campus_handover.ifc (Module 7)
]

for step in STEPS:
    print(f"\n----- {step} -----")
    result = subprocess.run([sys.executable, f"src/{step}"], check=False)
    if result.returncode != 0:
        sys.exit(f"Stopped: {step} failed. Fix it and run again.")
print("\nAll done: data/twin.db is rebuilt.")
