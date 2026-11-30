"""The files this repository uses but does not contain: name, where it is expected, where it came from, SHA-256
(inputs.lock.json at the repository root). Builds check their inputs against the lock before running, so an output
can always be traced to exact inputs; the files themselves are not redistributed.

    python -m glyph_pdf.inputs            verify every input present on this machine
    python -m glyph_pdf.inputs --add NAME PATH "SOURCE"   record a new input (computes its SHA-256)
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from .paths import ROOT

LOCK = ROOT / "inputs.lock.json"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load() -> dict:
    return json.loads(LOCK.read_text(encoding="utf-8"))["inputs"]


def path(name: str) -> Path:
    p = Path(load()[name]["path"])
    return p if p.is_absolute() else ROOT / p


def needed(stages) -> list[str]:
    """The inputs the given outputs need ("stages" in the lock: "1" glyph-2002-accessible, "2" glyph-2002-modern-fonts,
    "3" glyph-2026); the others are optional for them ("optional": outputs that use an input when it is there, as
    glyph-2026 does its fonts, which installed fonts can stand in for)."""
    return [k for k, v in load().items() if set(v.get("stages", "123")) & set(stages)]


def verify(names=None, missing_ok=False) -> dict:
    """{name: "ok" | "missing" | "MISMATCH <sha>"}; raises on a mismatch, or on a missing file unless missing_ok."""
    lock = load()
    out = {}
    for name in names or lock:
        e = lock[name]
        p = path(name)
        if not p.exists():
            out[name] = "missing"
            if not missing_ok:
                raise FileNotFoundError(f"input {name}: {p} not found (see inputs.lock.json for its source)")
            continue
        got = _sha(p)
        out[name] = "ok" if got == e["sha256"] else f"MISMATCH {got}"
        if got != e["sha256"]:
            raise ValueError(f"input {name}: {p} has SHA-256 {got}, the lock records {e['sha256']}")
    return out


def add(name: str, p: str, source: str) -> None:
    data = json.loads(LOCK.read_text(encoding="utf-8")) if LOCK.exists() else {"inputs": {}}
    q = Path(p).absolute()                   # as given, not resolved: an inputs/ symlink stays inputs/<name>
    rel = q.relative_to(ROOT) if q.is_relative_to(ROOT) else q
    data["inputs"][name] = {"path": str(rel), "source": source, "sha256": _sha(q)}
    data["inputs"] = dict(sorted(data["inputs"].items()))
    LOCK.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--add"]:
        add(*sys.argv[2:5])
    else:
        for k, v in verify(missing_ok=True).items():
            print(f"{v:8} {k}")
