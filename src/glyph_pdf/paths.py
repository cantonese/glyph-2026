"""Where things are: the repository root, build outputs (not committed), reviewed decisions (committed)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
DECISIONS = ROOT / "decisions"


def source_date() -> str:
    """The outputs' creation date (UNIX time): SOURCE_DATE_EPOCH when set, else the code's git commit time - never
    the clock, so one commit and one set of inputs rebuild byte-identical outputs."""
    import os
    import subprocess
    if os.environ.get("SOURCE_DATE_EPOCH"):
        return os.environ["SOURCE_DATE_EPOCH"]
    r = subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() or "0"
