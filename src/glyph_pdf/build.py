"""All stages, in order: verify inputs → extract the tables → stage 1 (period fonts) and 2 (modern fonts) → stage 3
(glyph-2026.pdf) → the chain-of-custody record.

    uv run python -m glyph_pdf.build [--only 3]

--only (comma-separated: 1 glyph-2002-accessible, 2 glyph-2002-modern-fonts, 3 glyph-2026) builds just those outputs,
and needs just their inputs (inputs.lock.json "stages"); the record then covers those stages.
"""
import sys

from . import custody, extract, inputs, restructure, typeset


def main(argv):
    stages = ("1", "2", "3")
    if "--only" in argv:
        stages = tuple(sorted(set(argv[argv.index("--only") + 1].split(","))))
    if not set(stages) <= {"1", "2", "3"}:
        raise SystemExit(f"--only takes stages 1, 2, 3: {','.join(stages)}")
    print(inputs.verify(inputs.needed(stages), missing_ok=False))
    extract.run()
    if "1" in stages:
        typeset.run("period")
    if "2" in stages:
        typeset.run("modern")
    if "3" in stages:
        restructure.build()
    custody.run(stages)


if __name__ == "__main__":
    main(sys.argv[1:])
