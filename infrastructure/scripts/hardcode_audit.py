#!/usr/bin/env python3
"""Automated Hardcode Audit Script (CI Job).

Enforces Global Rule Block (Modules 4, 8 & 9): Zero hardcoded business literals in
production backend, web, mobile, and shared package code.
Scans:
- apps/api/app
- apps/web/app, apps/web/components, apps/web/hooks
- apps/mobile
- packages/shared-types/src, packages/api-client/src

Usage:
    python infrastructure/scripts/hardcode_audit.py [--verbose]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent.parent
SCAN_DIRS: list[tuple[Path, tuple[str, ...]]] = [
    (WORKSPACE_ROOT / "apps" / "api" / "app", ("*.py",)),
    (WORKSPACE_ROOT / "apps" / "web" / "app", ("*.ts", "*.tsx")),
    (WORKSPACE_ROOT / "apps" / "web" / "components", ("*.ts", "*.tsx")),
    (WORKSPACE_ROOT / "apps" / "web" / "hooks", ("*.ts", "*.tsx")),
    (WORKSPACE_ROOT / "apps" / "mobile" / "src", ("*.ts", "*.tsx")),
    (WORKSPACE_ROOT / "apps" / "mobile" / "app", ("*.ts", "*.tsx")),
    (WORKSPACE_ROOT / "packages" / "shared-types" / "src", ("*.ts",)),
    (WORKSPACE_ROOT / "packages" / "api-client" / "src", ("*.ts",)),
]

IGNORED_PATH_PATTERNS = [
    r"[\\/]tests[\\/]",
    r"[\\/]__tests__[\\/]",
    r"[\\/]migrations[\\/]",
    r"[\\/]\.venv[\\/]",
    r"[\\/]node_modules[\\/]",
    r"[\\/]\.next[\\/]",
    r"[\\/]data[\\/]seeds[\\/]",
    r"[\\/]seed.*\.py$",
    r"\.test\.(ts|tsx)$",
    r"\.spec\.(ts|tsx)$",
]

AUDIT_PATTERNS = [
    {
        "id": "HARDCODED_TAX_RATE",
        "description": "Hardcoded GST / Tax rate literal (must load from tax_configurations / tax_rules)",
        "regex": re.compile(
            r"\b(0\.18|0\.09|18\.0|tax_rate\s*=\s*18|gst_rate\s*=\s*18)\b",
            re.IGNORECASE,
        ),
        "allowed_in": [
            r"pricing_schemas\.py",
            r"pricing_service\.py",
            r"models\.py",
            # Legacy Module 1 super-admin subscription modal allowlist
            r"apps/web/components/super-admin/RenewalModal\.tsx",
        ],
    },
    {
        "id": "HARDCODED_PREFIX_CONCAT",
        "description": "Hardcoded document prefix concatenation (must use NumberingService)",
        "regex": re.compile(
            r"""(?:["'](?:SMP-|INW-|CUST-|JC-|RPT-|INV-|QUO-|PI-|CN-|DN-|RCP-|EXP-)[a-zA-Z0-9_-]*["']\s*\+)"""
        ),
        "allowed_in": [r"numbering_service\.py", r"numbering_schemas\.py"],
    },
    {
        "id": "HARDCODED_CURRENCY_SYMBOL",
        "description": "Hardcoded currency symbol literal (must be formatted dynamically from settings)",
        "regex": re.compile(r"""(?<!\w)(?:["']₹["']|["']Rs\.?["'])(?!\w)"""),
        "allowed_in": [
            r"localization_options\.json",
            r"hardcode_audit\.py",
            # Legacy M1-M6 currency display allowlist pending M4 formatter rollout:
            r"apps/web/app/lab/customers/",
            r"apps/web/app/lab/inward/",
            r"apps/web/app/platform/plans/",
            r"apps/web/components/settings/PricingManagementPanel\.tsx",
        ],
    },
    {
        "id": "HARDCODED_SPEC_EXAMPLE_LITERALS",
        "description": "Copied spec example customer/document/HSN literal (Global Rule 11 violation)",
        "regex": re.compile(
            r"""(?:ABC Construction|XYZ Builders|PQR Developers|CBM2 Aggregate Sieve Analysis|"INV/2026-27/0001"|"998346")""",
            re.IGNORECASE,
        ),
        "allowed_in": [
            r"seeds[\\/]",
            r"hardcode_audit\.py",
            # Legacy Module 4 catalogue column/schema default allowlist (overridden by M9 HsnSacMaster)
            r"apps/api/app/modules/catalogues/lab_test_schemas\.py",
            r"apps/api/app/modules/catalogues/models\.py",
        ],
    },
    {
        "id": "HARDCODED_REJECTION_REASONS",
        "description": "Hardcoded rejection reason strings (must read from ReasonCatalogue/RejectionReasonMaster)",
        "regex": re.compile(
            r"""["'](?:insufficient sample quantity|damaged sample|improper packaging|missing identification|incorrect sample details)["']""",
            re.IGNORECASE,
        ),
        "allowed_in": [
            r"seeds[\\/]",
            r"models\.py",
            r"schemas\.py",
            r"test_",
            # Legacy Module 5 inward console option allowlist
            r"apps/web/components/lab/inward/CounterIntakeConsole\.tsx",
        ],
    },
]


def is_ignored(path: Path) -> bool:
    posix_path = str(path).replace("\\", "/")
    return any(
        re.search(pat.replace("\\", "/"), posix_path) for pat in IGNORED_PATH_PATTERNS
    )


def audit_file(file_path: Path, verbose: bool = False) -> list[dict[str, str | int]]:
    violations: list[dict[str, str | int]] = []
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
        stripped = line.strip()
        if (
            stripped.startswith("#")
            or stripped.startswith("//")
            or stripped.startswith("/*")
        ):
            continue

        for rule in AUDIT_PATTERNS:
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
    parser = argparse.ArgumentParser(description="Global Rule Hardcode Audit Scanner")
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Detailed scan output"
    )
    args = parser.parse_args()

    print(
        "[Hardcode Audit] Starting CI scan across backend, web, mobile, and shared packages..."
    )
    targets: list[Path] = []

    for root_dir, globs in SCAN_DIRS:
        if not root_dir.exists():
            continue
        for pattern in globs:
            for src_file in root_dir.rglob(pattern):
                if not is_ignored(src_file):
                    targets.append(src_file)

    targets = sorted(set(targets))
    all_violations: list[dict[str, str | int]] = []
    for file_path in targets:
        all_violations.extend(audit_file(file_path, verbose=args.verbose))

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
