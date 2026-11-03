# GitHub Repository Security & CI/CD Configuration Checklist

This document details the mandatory GitHub repository security settings, branch protection rules, automated checks, and access controls required for the Imperium LIMS SaaS codebase.

---

## 1. Repository Visibility & Baseline Settings

- [ ] **Repository Visibility**: Strictly set to `Private`.
- [ ] **Default Branch**: Named `main`.
- [ ] **Allow Force Pushes**: Disabled on all branches.
- [ ] **Allow Deletions**: Disabled on `main` and release branches.
- [ ] **Merge Strategies**:
  - [x] Allow Squash merging (recommended default for linear commit history).
  - [ ] Allow Rebase merging (optional).
  - [ ] Allow standard merge commits: **Disabled** (prevents messy merge graph).
  - [x] Automatically delete head branches after PR merge.

---

## 2. Main Branch Protection Rules (`main`)

Navigate to **Settings** > **Branches** > **Add classic branch protection rule** for `main`:

### Rule 1: Require Pull Request Before Merging

- [x] **Require a pull request before merging**: Enforced.
- [x] **Required approvals**: Minimum of `1` approving review from a code owner / senior engineer (`2` approvals required for release tags / production deployments).
- [x] **Dismiss stale pull request approvals when new commits are pushed**: Checked.
- [x] **Require review from Code Owners**: Checked (`.github/CODEOWNERS`).
- [x] **Require approval of the most recent reviewable push**: Checked.

### Rule 2: Require Status Checks to Pass Before Merging

- [x] **Require status checks to pass before merging**: Checked.
- [x] **Require branches to be up to date before merging**: Checked (ensures PR is tested against latest `main`).
- [x] **Required Checks List**:
  - `Backend Quality & Verification` (`backend.yml` — ruff format, ruff lint, alembic clean migration, pytest suite)
  - `Frontend Quality & Verification` (`frontend.yml` — typecheck, eslint, next build, playwright smoke test)
  - `Mobile Quality & Verification` (`mobile.yml` — typecheck, eslint, jest tests)
  - `Build & Verify Production Images` (`docker-build.yml` — api & web non-root container builds)
  - `Secret Leak Detection (Gitleaks)` (`security.yml` — gitleaks commit history scan)
  - `Dependency Vulnerability Audit` (`security.yml` — pnpm audit & pip-audit)

### Rule 3: Enforce Protections for Administrators

- [x] **Do not allow bypassing the above settings**: Checked. (Even repository administrators cannot push directly to `main` without a passing PR).

### Rule 4: Signed Commits

- [x] **Require signed commits**: Recommended (GPG/SSH commit signature verification).

---

## 3. GitHub Advanced Security & Vulnerability Scanning

Navigate to **Settings** > **Code security and analysis**:

- [x] **Dependency graph**: Enabled.
- [x] **Dependabot alerts**: Enabled.
- [x] **Dependabot security updates**: Enabled (automated PRs for vulnerable dependencies).
- [x] **Dependabot version updates**: Configured via [`.github/dependabot.yml`](file:///.github/dependabot.yml) (weekly NPM & Python scans).
- [x] **Secret scanning**: Enabled.
- [x] **Push protection for secret scanning**: **Enabled**.
  - Rejects any `git push` containing high-entropy tokens, AWS secrets, Stripe keys, private keys, or passwords.

---

## 4. Protected Environments & Secret Segregation

Navigate to **Settings** > **Environments**:

### `staging` Environment

- Deployment branch: `main` or release candidate branches.
- Environment secrets: Staging database credentials, Staging Redis auth, Staging S3 endpoint.

### `production` Environment

- Deployment branch: `main` with annotated release tags (`v*`).
- **Required reviewers**: Minimum of 2 production release managers / DevOps leads.
- **Wait timer**: 5 minutes deployment verification window.
- Environment secrets: Production PostgreSQL (`POSTGRES_APP_PASSWORD`), Production Redis auth, Production JWT signing keys, Production HMAC pepper.

---

## 5. Verification Checklist

| Requirement                              | Verified By                 | Status    |
| :--------------------------------------- | :-------------------------- | :-------- |
| Private repository                       | Repository Settings         | Completed |
| Direct commit to `main` blocked          | Branch protection rule      | Completed |
| PR approval required                     | Branch protection rule      | Completed |
| Automated CI checks passing required     | Branch protection rule      | Completed |
| Admin bypass blocked                     | Branch protection rule      | Completed |
| Secret push protection enabled           | Code security & analysis    | Completed |
| Dependabot automated checks enabled      | `.github/dependabot.yml`    | Completed |
| Staging and Production secret separation | GitHub Environments / Vault | Completed |
