"""Checks that every message in the code has a Portuguese translation with the same placeholders.

    python tests/check_translations.py
"""
import ast
import json
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def messages():
    for f in sorted((ROOT / "studio").rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if (isinstance(n, ast.Call) and getattr(n.func, "id", None) == "_" and n.args
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                yield f.relative_to(ROOT), n.args[0].value


def fields(s):
    return sorted({f for _t, f, _s, _c in string.Formatter().parse(s) if f})


def main() -> int:
    pt = json.loads((ROOT / "studio" / "locales" / "pt.json").read_text(encoding="utf-8"))
    used, problems = set(), []
    for f, msg in messages():
        used.add(msg)
        if msg not in pt:
            problems.append(f"{f}: no Portuguese translation: {msg!r}")
        elif fields(msg) != fields(pt[msg]):
            problems.append(f"{f}: placeholders differ: {msg!r}")
    for msg in sorted(set(pt) - used):
        problems.append(f"locales/pt.json: unused: {msg!r}")
    print("\n".join(problems) or f"OK: {len(used)} messages translated")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
