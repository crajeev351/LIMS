# Imperium LIMS — Database Conventions & Architectural Standards

This document specifies mandatory conventions and constraints governing all relational database schema design, models, migrations, and transactional behaviors for Imperium LIMS.

---

## 1. Constraint & Index Naming Conventions

All PostgreSQL database constraints and indexes must follow standard explicit naming patterns to prevent non-deterministic, database-generated identifiers and ensure seamless Alembic migrations across environments:

| Entity Type           | Naming Pattern                                                | Example                        |
| :-------------------- | :------------------------------------------------------------ | :----------------------------- |
| **Index**             | `ix_%(column_0_label)s`                                       | `ix_users_email`               |
| **Unique Constraint** | `uq_%(table_name)s_%(column_0_name)s`                         | `uq_laboratories_license_hash` |
| **Check Constraint**  | `ck_%(table_name)s_%(constraint_name)s`                       | `ck_subscriptions_valid_dates` |
| **Foreign Key**       | `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s` | `fk_users_tenant_id_tenants`   |
| **Primary Key**       | `pk_%(table_name)s`                                           | `pk_users`                     |

In SQLAlchemy, these are globally enforced via the metadata naming convention dictionary:

```python
POSTGRES_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
metadata = MetaData(naming_convention=POSTGRES_NAMING_CONVENTION)
```

---

## 2. Primary Keys: Server-Side UUIDv4

- **No Autoincrementing Integers:** Sequential integer primary keys expose tenant row counts and enable enumeration attacks.
- **Default Generation:** Primary keys use PostgreSQL `UUID` with a server-side default expression `gen_random_uuid()`:
  ```python
  id: Mapped[uuid.UUID] = mapped_column(
      UUID(as_uuid=True),
      primary_key=True,
      default=uuid.uuid4,
      server_default=text("gen_random_uuid()"),
  )
  ```
- **Client-Side Generation:** When batch inserting or generating deterministic IDs, client applications may generate UUIDv4 directly in Python without waiting for a database round-trip.

---

## 3. Timestamp Invariants: UTC Only

- **Timezone Awareness:** All timestamp columns must be defined as `DateTime(timezone=True)`.
- **UTC Server Defaults:** Default values must enforce UTC:
  ```python
  created_at: Mapped[datetime] = mapped_column(
      DateTime(timezone=True),
      server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
      nullable=False,
  )
  updated_at: Mapped[datetime] = mapped_column(
      DateTime(timezone=True),
      server_default=text("TIMEZONE('utc', CURRENT_TIMESTAMP)"),
      onupdate=func.now(),
      nullable=False,
  )
  ```

---

## 4. Monetary & Financial Precision

- **Never Use Float/Double:** Floating point types introduce IEEE 754 precision errors.
- **Fixed-Scale Decimal:** Financial amounts, subscription fees, and invoices must use `Numeric(precision=12, scale=2)` (or higher precision where specified):
  ```python
  amount: Mapped[Decimal] = mapped_column(
      Numeric(precision=12, scale=2),
      nullable=False,
  )
  ```

---

## 5. Deletion Strategy: Hard vs. Soft Delete

Imperium LIMS strictly defines when soft deletion is permissible:

1. **Soft Delete ONLY Where Legally / Auditably Justified:**
   - Permitted for medical records, test results, laboratory samples, audit trails, and subscribed laboratory entities where regulatory compliance (HIPAA, ISO 15189, 21 CFR Part 11) mandates retention.
   - Requires explicit `deleted_at: DateTime(timezone=True)` column, `deleted_by: UUID` reference, and filtering via SQLAlchemy query criteria or RLS.
2. **Hard Delete as Default for Ephemeral / Unactivated Entities:**
   - Unactivated registration tokens, expired OTP verification codes, transient user invitation requests, and rate-limiting records MUST be hard-deleted upon expiration or completion.
   - Prevents database bloat and ensures personal data minimization (GDPR compliance).

---

## 6. Cascade Safety: No Uncontrolled Cascades

- **No Implicit Cascading Across Tenants:** `ON DELETE CASCADE` must **NEVER** cascade across tenant boundaries.
- **Explicit Deletion Flows:** Relational deletions involving lab data must be handled through explicit, audit-logged service transactions. Foreign keys to `tenants` or `laboratories` must specify `ON DELETE RESTRICT` (or `ON DELETE NO ACTION`) to prevent accidental wipeouts of multi-tenant data trees.
