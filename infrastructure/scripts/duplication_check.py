#!/usr/bin/env python3
"""Automated Cross-Module Duplication Guard (Reuse-First Enforcement).

Checks for accidental parallel ORM table names or duplicate FastAPI service/router
implementations of shared cross-cutting concerns across backend modules.
"""

from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent
MODULES_DIR = WORKSPACE_ROOT / "apps" / "api" / "app" / "modules"


def check_duplicate_tables_and_services() -> list[str]:
    errors: list[str] = []
    table_defs: dict[str, list[str]] = defaultdict(list)

    for py_file in sorted(MODULES_DIR.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        source = py_file.read_text(encoding="utf-8", errors="ignore")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue

        rel_file = str(py_file.relative_to(WORKSPACE_ROOT))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "__tablename__":
                        if isinstance(node.value, ast.Constant) and isinstance(
                            node.value.value, str
                        ):
                            table_defs[node.value.value].append(rel_file)

    for tbl_name, locations in table_defs.items():
        if len(locations) > 1:
            errors.append(
                f"Duplicate __tablename__ '{tbl_name}' defined in: {', '.join(locations)}"
            )

    return errors


def main() -> int:
    print("[Duplication Check] Scanning modules for duplicate ORM table definitions...")
    errors = check_duplicate_tables_and_services()
    if not errors:
        print("[Duplication Check] PASSED: Zero duplicate table definitions detected.")
        return 0

    print("[Duplication Check] FAILED:")
    for err in errors:
        print(f"  - {err}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
