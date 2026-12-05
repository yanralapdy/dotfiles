# Builder Session Discovery Protocol

How `e2e-checklist` gathers concrete, verified facts from an already-running builder session
before writing a single test case.

---

## 1. Derive Suggested `project_name`, `plan_name`, and `phase_name`

Before prompting the user in Step 1, detect helpful defaults silently:
- **Project**: Current workspace directory basename (e.g., `prosper`) or the `<project>` segment
  from any active `~/brain-dump/plans/<project>/<plan>/plan.md` referenced in this session.
- **Plan / Feature**: The `<plan>` segment from the active plan path, or the current git branch
  name stripped of prefixes (`feat/`, `feature/`, `fix/`, `plan/`).
- **Phase**: The active phase title / detail filename from the session (e.g.,
  `phase-1-cancel-and-locks`), or `all-suites` when covering the whole branch.

Present detected names as `(Recommended)` alongside existing directories in `<e2e_root>`.

---

## 2. Extract Real Test Surfaces From the Codebase

Inspect what actually changed in this session/phase (read-only):

1. **Git scope**: Run `git branch --show-current`, `git status -s`, and `git diff --stat` (or
   `git log <base>..HEAD --stat`) to list every modified backend, frontend, migration, route,
   and test file.
2. **WEB UI routes & components**: Read touched routes and `.vue`/`.tsx` pages to extract:
   - Exact URLs (create/edit paths, tab query params).
   - Exact button labels (`Save`, `Approve`, `Reject`, `Cancel DN`, `Nullify DN`) and visibility
     conditions (roles, statuses, print/cancel lockouts).
   - Exact client-side validations (e.g., max brokerage %, required dropdowns, required file uploads).
3. **API / Swagger endpoints & DTOs**: Read touched API routes and Request DTOs to extract:
   - Exact HTTP methods & paths (e.g., `POST /api/transaction/closings`, `POST /api/transaction/dncns/{dncn_number}/cancel`).
   - Exact enum values (verify the real PHP/TS enum backing integer or string — never guess!).
   - Exact validation rules & `422` / `403` error messages.
4. **Database schema & models**: Read migrations and model casts/enums so every DB assertion uses
   real table names, real column names, and real enum backing values.

---

## 3. Verify Runtime Prerequisites Against the Local Environment

Before putting any credential, code, or command into Section 0 (Pre-Flight Setup), verify it:
- **Local URLs**: Confirm `APP_URL` (e.g., `http://localhost:8018`) and Swagger URL from `.env`/config.
- **Test accounts**: Confirm emails, roles/teams, and dev password actually match the local DB
  (never guess `"password"` without checking the seeder or hashing against DB!).
- **Master/seed codes**: Confirm every code used in UI steps or JSON payloads (`insured_code`,
  `insurer_code`, `subbrokerage_code`, etc.) exists in the local DB.
- **Dependent services**: Note any local sidecar services needed by the phase (e.g., Vite HMR,
  PDF doc-service on port `8020`, Redis/queue worker).
- **API auth token**: Provide the exact one-line command to mint a working Bearer token (e.g.,
  Sanctum `createToken`).
