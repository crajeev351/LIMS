# Contributing to Imperium LIMS Platform

Thank you for contributing to the Imperium Laboratory Information Management System (LIMS) multi-tenant SaaS platform.

---

## 1. Traceability Requirement

**Core Rule:**
Every commit, branch, and Pull Request **must be traceable to a specific task, level ID, or module requirement** in the system architecture specification (`ROADMAP.md` / `Module_0_and_1.pdf`). Uncorrelated changes or ad-hoc refactorings will not be approved.

---

## 2. Branching Strategy

Our git branching model follows a structured GitFlow pattern:

| Branch Pattern            | Purpose                                                     | Source Branch            | Target Branch        |
| :------------------------ | :---------------------------------------------------------- | :----------------------- | :------------------- |
| `main`                    | Production-ready, deployed code. Direct commits prohibited. | `release/*` / `hotfix/*` | N/A                  |
| `develop`                 | Integration branch for approved features.                   | `main`                   | `main` (via release) |
| `feature/L<level>-<name>` | Feature development bound to a roadmap level.               | `develop`                | `develop`            |
| `fix/<issue-id>-<name>`   | Non-critical bug fixes during development or QA.            | `develop`                | `develop`            |
| `hotfix/<patch-version>`  | Critical production fixes requiring immediate release.      | `main`                   | `main` & `develop`   |
| `release/<version>`       | Release preparation, final staging verification.            | `develop`                | `main` & `develop`   |

### Branch Naming Conventions

- `feature/L0.1-monorepo-foundation`
- `feature/L1.4-laboratory-onboarding`
- `fix/L1.8-redemption-concurrency-lock`
- `hotfix/v1.0.1-patch-jwt-expiry`

---

## 3. Commit Message Standards

All commits must follow the [Conventional Commits](https://www.conventionalcommits.org/) specification:

- `feat(auth): implement TOTP verification for super admin (L1.3)`
- `fix(tenant): ensure connection reset runs on checkout (L0.4)`
- `test(licenses): add concurrent redemption race condition test (L1.8)`
- `docs(security): establish secrets management guidelines (L0.1)`
- `chore(repo): configure pre-commit hooks and dependabot (L0.1)`

---

## 4. Quality & Verification Gates

Before submitting a Pull Request:

1. **Linting & Formatting:**
   Backend must be clean with Ruff (`ruff check .` and `ruff format --check .`).
   Frontend must be clean with ESLint and Prettier (`pnpm lint` and `pnpm format:check`).
2. **Type Checking:**
   `tsc --noEmit` must pass with zero errors in strict mode.
   `mypy` must pass without unhandled type errors.
3. **Automated Tests:**
   Every feature must include accompanying Pytest or Playwright tests. No regressions permitted.
4. **Pre-Commit Hooks:**
   Must pass all pre-commit hooks (Ruff, Prettier, Gitleaks) locally.
5. **No Hardcoded Secrets:**
   Verify that `.env` files and credentials are not staged. Follow `docs/security/secrets-policy.md`.
