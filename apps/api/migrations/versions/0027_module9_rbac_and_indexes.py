"""Module 9 Part L9.13 — RBAC Role Templates, Billing Permissions & Query Performance Indexes.

Revision ID: 0027_module9_rbac_and_indexes
Revises: 0026_fix_receipt_immutable_trigger
Create Date: 2026-12-02
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0027_module9_rbac_and_indexes"
down_revision: str | None = "0026_fix_receipt_immutable_trigger"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEED_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "seeds" / "module9_policies_and_labels.json"
)


def _load_seed() -> dict[str, Any]:
    return dict(json.loads(_SEED_PATH.read_text(encoding="utf-8")))


def upgrade() -> None:
    seed = _load_seed()
    conn = op.get_bind()

    # 1. Performance indexes for M9 high-volume reporting & dashboard queries
    op.create_index(
        "ix_payments_tenant_date_status",
        "payments",
        ["tenant_id", "payment_date", "status"],
    )
    op.create_index(
        "ix_credit_notes_tenant_date",
        "credit_notes",
        ["tenant_id", "credit_note_date"],
    )
    op.create_index(
        "ix_debit_notes_tenant_date",
        "debit_notes",
        ["tenant_id", "debit_note_date"],
    )
    op.create_index(
        "ix_refunds_tenant_date",
        "refunds",
        ["tenant_id", "refund_date"],
    )

    # 2. Idempotently ensure Module 9 Permission rows exist (from JSON catalogue)
    perm_insert = sa.text(
        """
        INSERT INTO permissions (id, module, action, scope, code, name, description, is_active)
        SELECT gen_random_uuid(), :mod, :act, 'all', :code, :name, :descr, true
        WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = :code)
        """
    )
    for mod_entry in seed.get("module9_permissions_seed", []):
        module_name = str(mod_entry["module"])
        for action_name in mod_entry.get("actions", []):
            act = str(action_name)
            code = f"{module_name}:{act}:all"
            name = f"{module_name} {act.title()} (All)"
            conn.execute(
                perm_insert,
                {
                    "mod": module_name,
                    "act": act,
                    "code": code,
                    "name": name,
                    "descr": f"Module 9 billing operation permission: {code}",
                },
            )

    # 3. Ensure system role templates exist & map role_permissions idempotently
    role_insert = sa.text(
        """
        INSERT INTO roles (
            id, tenant_id, name, code, description,
            is_system_template, is_active, can_approve_work, can_access_sensitive
        )
        SELECT
            gen_random_uuid(), NULL, :r_name, :r_code, :r_desc,
            true, true, :can_approve, :can_sensitive
        WHERE NOT EXISTS (SELECT 1 FROM roles WHERE tenant_id IS NULL AND code = :r_code)
        """
    )
    rp_insert = sa.text(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON p.module = :mod AND p.action IN :acts AND p.scope = 'all'
        WHERE r.tenant_id IS NULL AND r.code = :r_code
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp
              WHERE rp.role_id = r.id AND rp.permission_id = p.id
          )
        """
    ).bindparams(sa.bindparam("acts", expanding=True))

    for tpl in seed.get("module9_role_templates", []):
        r_code = str(tpl["code"])
        conn.execute(
            role_insert,
            {
                "r_name": str(tpl["name"]),
                "r_code": r_code,
                "r_desc": str(tpl["description"]),
                "can_approve": bool(tpl.get("can_approve_work", False)),
                "can_sensitive": bool(tpl.get("can_access_sensitive", False)),
            },
        )
        for grant in tpl.get("grants", []):
            acts = [str(a) for a in grant.get("actions", [])]
            if acts:
                conn.execute(
                    rp_insert,
                    {"mod": str(grant["module"]), "acts": acts, "r_code": r_code},
                )

    # 4. Update existing LAB_ADMIN, LAB_DIRECTOR, SECTION_HEAD templates cleanly
    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON p.module IN ('Billing', 'Payments')
        WHERE r.tenant_id IS NULL AND r.code IN ('LAB_ADMIN', 'LAB_DIRECTOR')
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id
          );
        """
    )
    op.execute(
        """
        INSERT INTO role_permissions (id, tenant_id, role_id, permission_id)
        SELECT gen_random_uuid(), NULL, r.id, p.id
        FROM roles r
        JOIN permissions p ON p.module = 'Billing' AND p.action = 'view' AND p.scope = 'all'
        WHERE r.tenant_id IS NULL AND r.code = 'SECTION_HEAD'
          AND NOT EXISTS (
              SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id
          );
        """
    )


def downgrade() -> None:
    op.drop_index("ix_refunds_tenant_date", table_name="refunds")
    op.drop_index("ix_debit_notes_tenant_date", table_name="debit_notes")
    op.drop_index("ix_credit_notes_tenant_date", table_name="credit_notes")
    op.drop_index("ix_payments_tenant_date_status", table_name="payments")

    seed = _load_seed()
    conn = op.get_bind()
    tpl_codes = [str(tpl["code"]) for tpl in seed.get("module9_role_templates", [])]
    if tpl_codes:
        del_rp = sa.text(
            """
            DELETE FROM role_permissions
            WHERE role_id IN (SELECT id FROM roles WHERE tenant_id IS NULL AND code IN :codes)
            """
        ).bindparams(sa.bindparam("codes", expanding=True))
        del_roles = sa.text(
            "DELETE FROM roles WHERE tenant_id IS NULL AND code IN :codes"
        ).bindparams(sa.bindparam("codes", expanding=True))
        conn.execute(del_rp, {"codes": tpl_codes})
        conn.execute(del_roles, {"codes": tpl_codes})
