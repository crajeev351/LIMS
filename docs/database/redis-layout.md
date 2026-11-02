# Imperium LIMS — Redis Logical Database & Namespace Architecture

This document specifies the logical database separation, key namespaces, TTL policies, and security hardening rules for Redis in Imperium LIMS.

---

## 1. Logical Database Separation Matrix

To prevent namespace collisions, cross-subsystem cache invalidation errors, and eviction interference between ephemeral cache and critical task queues, Redis divides workloads across dedicated logical databases:

| Database Number | Logical Purpose         | Primary Key Prefix        | Eviction Policy | Description                                               |
| :-------------- | :---------------------- | :------------------------ | :-------------- | :-------------------------------------------------------- |
| **DB 0**        | Application Cache       | `cache:` / `tenant:{id}:` | `allkeys-lru`   | Ephemeral cached queries, session metadata, UI states     |
| **DB 1**        | Celery Task Broker      | `celery:`                 | `noeviction`    | Asynchronous task queues (`default`, `reports`, etc.)     |
| **DB 2**        | Celery Result Backend   | `celery-task-meta-`       | `volatile-lru`  | Task completion states and return values (TTL 24 hours)   |
| **DB 3**        | Rate Limiting           | `ratelimit:`              | `volatile-lru`  | Sliding window request counters with strict TTLs          |
| **DB 4**        | Temporary State & Locks | `temp:` / `lock:`         | `noeviction`    | Distributed idempotency locks and verification OTP tokens |

---

## 2. Key Prefix Conventions & Multi-Tenancy

Every cached entity in DB 0 must follow strict namespacing to prevent cross-tenant data leaks and allow single-tenant cache invalidation:

### 2.1 Tenant-Scoped Cache Keys

```
tenant:{tenant_id}:{subsystem}:{entity_id}
```

_Examples:_

- `tenant:3fa85f64-5717-4562-b3fc-2c963f66afa6:settings:general`
- `tenant:3fa85f64-5717-4562-b3fc-2c963f66afa6:users:count`

### 2.2 Platform / Super Admin Cache Keys

```
platform:{subsystem}:{entity_id}
```

_Examples:_

- `platform:licenses:stats`
- `platform:system:features`

### 2.3 Rate Limiting Keys (DB 3)

```
ratelimit:{scope}:{identifier}
```

_Examples:_

- `ratelimit:login:ip:192.168.1.10`
- `ratelimit:activation:key:1234567890123456`

---

## 3. Security & Operational Hardening

1. **Mandatory Authentication:** Redis enforces password protection via `--requirepass`. Unauthenticated commands are rejected with `NOAUTH`.
2. **Private Network Isolation:** Redis runs exclusively within the Docker internal bridge network (`lims_internal`). It is never exposed publicly in production. In local development, port 6380 binds strictly to `127.0.0.1`.
3. **Deterministic Memory Limits:** Production instances enforce a hard ceiling (e.g. `maxmemory 1024mb`) with eviction policies matched to the database tier.
