# Imperium LIMS — Multi-Tenant SaaS Platform

Imperium LIMS is a production-grade, multi-tenant Testing Laboratory Information Management System built for **Imperium Official**.

---

## 1. Monorepo Architecture

This project is organized as a modular monolith within a single monorepo:

```text
lims-platform/
├── apps/
│   ├── web/              # Next.js 14/15 + Tailwind CSS web portal
│   ├── api/              # FastAPI (Python 3.12) modular backend service
│   └── mobile/           # React Native + Expo technician mobile application
├── packages/
│   ├── shared-types/     # Shared TypeScript domain contracts
│   ├── api-client/       # Typed frontend API client library
│   └── config/           # Shared ESLint, Prettier, and TypeScript configs
├── infrastructure/       # Container, reverse proxy, monitoring & backup scripts
├── docs/                 # Architecture, security, database & API documentation
├── ROADMAP.md            # Master Level-Wise Implementation Roadmap & Decisions
└── CONTRIBUTING.md       # Contribution, branching, and commit standards
```

---

## 2. Prerequisites

Ensure the following runtimes and tools are installed on your workstation:

- **Node.js:** `22.x LTS` (managed via `.nvmrc`)
- **pnpm:** `9.x+` (JavaScript package manager)
- **Python:** `3.12+` (managed via `.python-version`)
- **uv:** Latest stable (Python virtual environment and dependency manager)
- **Git:** Latest stable
- **Docker Desktop / Docker Engine:** With Compose V2

---

## 3. Quick Start & Setup

### 3.1 Clone & Environment Initialization

```bash
git clone <repo-url> lims-platform
cd lims-platform

# Create local environment configuration
cp .env.example .env
```

### 3.2 JavaScript / TypeScript Dependencies (Frontend & Mobile)

```bash
# Install all workspace dependencies
pnpm install

# Run type checks across packages
pnpm typecheck
```

### 3.3 Python Backend Dependencies

```bash
cd apps/api

# Sync Python virtual environment and locked dependencies
uv sync

# Run backend test suite
uv run pytest
```

---

## 4. Branching Strategy

Our development workflow enforces strict GitFlow and traceability:

- `main`: Production-ready releases.
- `develop`: Integration branch.
- `feature/L<level>-<short-name>`: Level-wise feature implementations (e.g. `feature/L0.1-monorepo-foundation`).
- `fix/*`: Bug fixes.
- `hotfix/*`: Production patches.

Refer to [CONTRIBUTING.md](file:///d:/LIMS%20platform/CONTRIBUTING.md) and [docs/security/secrets-policy.md](file:///d:/LIMS%20platform/docs/security/secrets-policy.md) for full engineering policies.
