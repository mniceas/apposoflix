#!/usr/bin/env python3
"""Textos da interface (chamadas a tr) e o que falta em cada tradução.  Uso: tools/textos.py [código do idioma]"""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "apposoflix"


def keys() -> dict[str, str]:
    """texto em português → onde aparece primeiro (arquivo:linha)"""
    found: dict[str, str] = {}
    for path in sorted(ROOT.glob("*.py")):
        for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr" and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                found.setdefault(n.args[0].value, f"{path.name}:{n.lineno}")
    return found


if __name__ == "__main__":
    lang = sys.argv[1] if len(sys.argv) > 1 else "en"
    have, want = json.loads((ROOT / "idiomas" / f"{lang}.json").read_text(encoding="utf-8")), keys()
    missing = [k for k in want if k not in have]
    unused = [k for k in have if k not in want]
    print(f"{lang}: {len(want)} textos, {len(missing)} sem tradução, {len(unused)} que o app não usa mais")
    for k in missing:
        print(f"  falta  {want[k]}  {k!r}")
    for k in unused:
        print(f"  sobra  {k!r}")
    sys.exit(bool(missing or unused))
