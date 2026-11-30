"""Get the public inputs: each input in inputs.lock.json with a "url" is downloaded to its path (inputs/<name>) unless
it is there already, and checked against its SHA-256. The others are not public (installed fonts, the Windows XP
fonts): an installed font identical to the locked one (same SHA-256, found in the usual font folders) can be linked into
inputs/ - the script offers; anything else missing it names, with where it should go. Which outputs need an input is its "stages"
("1" glyph-2002-accessible, "2" glyph-2002-modern-fonts, "3" glyph-2026): with --only, inputs no requested output
needs are left alone.

    uv run python -m glyph_pdf.fetch [--only 3] [--yes | --no]
        --only       comma-separated stages; default all
        --yes / --no link installed fonts without asking / don't (default: ask; don't when not run from a terminal)
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import inputs

UA = {"User-Agent": "glyph-pdf (fetching published sources)"}

FONT_DIRS = [Path.home() / "Library/Fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts"),
             Path("/System/Library/Fonts/Supplemental"), Path.home() / ".local/share/fonts", Path("/usr/share/fonts"),
             Path("/usr/local/share/fonts"), Path("C:/Windows/Fonts")]
FONT_EXT = (".ttf", ".ttc", ".otf", ".otc")


def installed(name: str, e: dict):
    """An installed copy of a font input: a file of that name in a standard font folder, with the locked SHA-256.
    -> (path, None) | (None, the copies found that differ) | (None, [])."""
    found = []
    for d in FONT_DIRS:
        if not d.is_dir():
            continue
        cands = [d / name] if d.name != "fonts" else list(d.rglob(name))     # Linux font trees nest
        for c in cands:
            if c.is_file() and c not in found:
                found.append(c)
    for c in found:
        if inputs._sha(c) == e["sha256"]:
            return c, None
    return None, found


def link_system_fonts(missing: list[str], answer: str | None) -> dict:
    """Offer to symlink installed fonts into inputs/ for the missing font inputs. answer: "yes" | "no" | None (ask;
    keep when not run from a terminal)."""
    lock, offers, out = inputs.load(), [], {}
    for name in missing:
        if not name.lower().endswith(FONT_EXT):
            continue
        src, differ = installed(name, lock[name])
        if src:
            offers.append((name, src))
        elif differ:
            out[name] = "installed, but not this version (SHA-256 differs): " + ", ".join(map(str, differ))
    if not offers:
        return out
    print("\nThese fonts are installed on this system, identical to the locked versions:")
    for name, src in offers:
        print(f"  {name:28} {src}")
    if answer == "yes":
        ok = True
    elif answer == "no" or not sys.stdin.isatty():
        ok = False
    else:
        ok = input("Symlink them into inputs/? [y/N] ").strip().lower() in ("y", "yes")
    for name, src in offers:
        p = inputs.path(name)
        if ok:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.symlink_to(src)
            out[name] = f"linked to the installed {src}"
        else:
            out[name] = f"installed at {src}; not linked"
    return out



def download(url: str, dest: Path) -> None:
    import urllib.request
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(dest)


def run(stages=None, answer=None) -> dict:
    out, missing = {}, []
    for name, e in inputs.load().items():
        if stages and not set(e.get("stages", [])) & set(stages) and not set(e.get("optional", [])) & set(stages):
            out[name] = "not needed for " + "+".join(stages)
            continue
        p = inputs.path(name)
        optional = not set(e.get("stages", [])) & set(stages or "123")
        if p.exists():
            out[name] = "present"
        elif e.get("url"):
            print(f"downloading {name} <- {e['url']}", flush=True)
            download(e["url"], p)
            out[name] = "downloaded"
        else:
            out[name] = (f"optional (stage {', '.join(e['optional'])} uses an installed font instead), not here: {p}"
                         if optional else f"MISSING, not public: put it at {p} ({e['source']})")
            missing.append(name)
            continue
        try:
            inputs.verify([name])
        except ValueError as err:
            out[name] += f"; MISMATCH: {err}"
    for name, v in link_system_fonts(missing, answer).items():
        out[name] = v
    return out


if __name__ == "__main__":
    only = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--only=")), None)
    if "--only" in sys.argv[1:]:
        only = sys.argv[sys.argv.index("--only") + 1]
    answer = "yes" if "--yes" in sys.argv else "no" if "--no" in sys.argv else None
    for k, v in run(only.split(",") if only else None, answer).items():
        print(f"{k}: {v}")
