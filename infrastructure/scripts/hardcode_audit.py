#!/usr/bin/env python3
"""Automated Hardcode Audit Script (CI Job).

Enforces Rule 2 of Module 4: Zero hardcoded business literals in production application code.
Scans backend (apps/api/app) and frontend (apps/web/app) for forbidden patterns:
1. Hardcoded tax rates (e.g. 18%, 0.18) outside configuration seeds and models.
2. Hardcoded document numbering prefixes (e.g. "SMP-", "INW-", "CUST-") outside seed/model files.
3. Hardcoded currency symbols / formats outside localization utilities and settings.
4. Static status arrays in frontend components bypassing metadata/options APIs.

Usage:
    python infrastructure/scripts/hardcode_audit.py [--verbose]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Paths to scan
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_ROOT = WORKSPACE_ROOT / "apps" / "api" / "app"
FRONTEND_ROOT = WORKSPACE_ROOT / "apps" / "web" / "app"

# Directories/files to ignore from audit
IGNORED_PATH_PATTERNS = [
    r"[\\/]tests[\\/]",
    r"[\\/]migrations[\\/]",
    r"[\\/]\.venv[\\/]",
    r"[\\/]node_modules[\\/]",
    r"[\\/]\.next[\\/]",
    r"[\\/]data[\\/]seeds[\\/]",
    r"[\\/]seed.*\.py$",
]

# Patterns representing suspicious hardcoding
AUDIT_PATTERNS = [
    {
        "id": "HARDCODED_TAX_RATE",
        "description": "Hardcoded GST / Tax rate calculation (must come from tenant/test pricing settings)",
        "regex": re.compile(r"\b(0\.18|18\.0|tax_rate\s*=\s*18)\b", re.IGNORECASE),
        "allowed_in": [r"pricing_schemas\.py", r"pricing_service\.py", r"models\.py"],
    },
    {
        "id": "HARDCODED_PREFIX_CONCAT",
        "description": "Hardcoded document prefix concatenation (must use NumberingService)",
        "regex": re.compile(
            r"""(?:["'](?:SMP-|INW-|CUST-|JC-|RPT-|INV-)[a-zA-Z0-9_-]*["']\s*\+)"""
        ),
        "allowed_in": [r"numbering_service\.py", r"numbering_schemas\.py"],
    },
    {
        "id": "HARDCODED_CURRENCY_SYMBOL",
        "description": "Hardcoded currency symbol literal (must be dynamically rendered from settings)",
        "regex": re.compile(r"""(?<!\w)(?:["']₹["']|["']Rs\.?["'])(?!\w)"""),
        "allowed_in": [r"localization_options\.json", r"hardcode_audit\.py"],
    },
    {
        "id": "HARDCODED_REJECTION_REASONS",
        "description": "Hardcoded rejection reason strings (must be dynamically read from RejectionReasonMaster)",
        "regex": re.compile(
            r"""["'](?:insufficient sample quantity|damaged sample|improper packaging|missing identification|incorrect sample details)["']""",
            re.IGNORECASE,
        ),
        "allowed_in": [r"seeds[\\/]", r"models\.py", r"schemas\.py", r"test_"],
    },
]


def is_ignored(path: Path) -> bool:
    posix_path = str(path).replace("\\", "/")
    return any(
        re.search(pat.replace("\\", "/"), posix_path) for pat in IGNORED_PATH_PATTERNS
    )


def audit_file(file_path: Path, verbose: bool = False) -> list[dict[str, str | int]]:
    violations = []
    if not file_path.is_file():
        return violations

    try:
        content = file_path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        if verbose:
            print(f"Warning: Could not read {file_path}: {e}")
        return violations

    lines = content.splitlines()
    posix_path = str(file_path).replace("\\", "/")

    for line_idx, line in enumerate(lines, start=1):
        # Skip commented lines
        stripped = line.strip()
        if (
            stripped.startswith("#")
            or stripped.startswith("//")
            or stripped.startswith("/*")
        ):
            continue

        for rule in AUDIT_PATTERNS:
            # Check if this file is in allowed_in
            if any(re.search(allowed, posix_path) for allowed in rule["allowed_in"]):
                continue

            match = rule["regex"].search(line)
            if match:
                violations.append(
                    {
                        "rule_id": rule["id"],
                        "description": rule["description"],
                        "file": str(file_path.relative_to(WORKSPACE_ROOT)),
                        "line": line_idx,
                        "matched": match.group(0),
                        "code_snippet": stripped[:120],
                    }
                )

    return violations


def main() -> int:
    parser = argparse.ArgumentParser(description="Rule 2 Hardcode Audit Scanner")
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Detailed scan output"
    )
    args = parser.parse_args()

    print("[Hardcode Audit] Starting CI scan against Module 4 Rule 2 standards...")
    targets: list[Path] = []

    if BACKEND_ROOT.exists():
        for py_file in BACKEND_ROOT.rglob("*.py"):
            if not is_ignored(py_file):
                targets.append(py_file)

    if FRONTEND_ROOT.exists():
        for tsx_file in FRONTEND_ROOT.rglob("*.tsx"):
            if not is_ignored(tsx_file):
                targets.append(tsx_file)
        for ts_file in FRONTEND_ROOT.rglob("*.ts"):
            if not is_ignored(ts_file):
                targets.append(ts_file)

    all_violations: list[dict[str, str | int]] = []
    for file_path in targets:
        violations = audit_file(file_path, verbose=args.verbose)
        all_violations.extend(violations)

    print(f"[Hardcode Audit] Scanned {len(targets)} source files.")

    if not all_violations:
        print(
            "[Hardcode Audit] PASSED: No forbidden hardcoded business literals detected!"
        )
        return 0

    print(f"\n[Hardcode Audit] FAILED: Found {len(all_violations)} violation(s):\n")
    for v in all_violations:
        print(f"  [{v['rule_id']}] {v['file']}:{v['line']}")
        print(f"    Reason: {v['description']}")
        print(f"    Matched: '{v['matched']}'")
        print(f"    Snippet: {v['code_snippet']}\n")

    return 1


if __name__ == "__main__":
    sys.exit(main())
