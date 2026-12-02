"""Module 9 Part L9.8 — Fix prevent_locked_financial_doc_mutation Trigger for payment_receipts.

Revision ID: 0026_fix_receipt_immutable_trigger
Revises: 0025_module9_numbering_section
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0026_fix_receipt_immutable_trigger"
down_revision: str | None = "0025_module9_numbering_section"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_locked_financial_doc_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.is_locked THEN
                    RAISE EXCEPTION 'Locked financial document % in % cannot be deleted', OLD.id, TG_TABLE_NAME;
                END IF;
                RETURN OLD;
            END IF;

            IF OLD.is_locked THEN
                IF TG_TABLE_NAME = 'payment_receipts' THEN
                    IF OLD.pdf_file_key IS NULL
                       AND NEW.pdf_file_key IS NOT NULL
                       AND NEW.is_locked = OLD.is_locked THEN
                        RETURN NEW;
                    END IF;
                ELSE
                    IF OLD.pdf_file_key IS NULL
                       AND NEW.pdf_file_key IS NOT NULL
                       AND NEW.is_locked = OLD.is_locked
                       AND NEW.status = OLD.status THEN
                        RETURN NEW;
                    END IF;
                END IF;
                RAISE EXCEPTION 'Locked financial document % in % is immutable', OLD.id, TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_locked_financial_doc_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.is_locked THEN
                    RAISE EXCEPTION 'Locked financial document % in % cannot be deleted', OLD.id, TG_TABLE_NAME;
                END IF;
                RETURN OLD;
            END IF;

            IF OLD.is_locked THEN
                IF (
                    OLD.pdf_file_key IS NULL
                    AND NEW.pdf_file_key IS NOT NULL
                    AND NEW.is_locked = OLD.is_locked
                    AND NEW.status = OLD.status
                ) THEN
                    RETURN NEW;
                END IF;
                RAISE EXCEPTION 'Locked financial document % in % is immutable', OLD.id, TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """)
