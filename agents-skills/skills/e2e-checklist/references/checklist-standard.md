# E2E Checklist Authoring Standard

Canonical specification used by `e2e-checklist` (standalone and via `plan-executor` /
`plan-branch-executor`) so **even a Gemini 4 Hydrogen medium-thinking model** can execute every
test case directly in the browser and write a complete QA report without guessing.

---

## 1. Directory & File Convention

Always resolve real host home (`REAL_HOME="${HOME%/.antigravity-profiles/*}"` inside Antigravity
secondary profiles):

```
<e2e_root>/                             # Default: ~/brain-dump/e2e (always confirm with user first)
└── <project_name>/                     # Mirrors plans/<project_name>/
    └── <plan_name>/                    # Mirrors plans/<project_name>/<plan_name>/
        └── <phase_name>/               # Kebab-case phase slug (e.g., phase-1-cancel-and-locks)
            ├── e2e-checklist.md        # Agent-executable runbook (written by e2e-checklist)
            ├── e2e-checklist.docx      # Human-readable Word doc (generated via md_to_docx.py)
            ├── e2e-jev.json            # Optional Jev + Playwright plan (written by jev-e2e-checklist)
            ├── jev-results.json        # Optional structured Jev run trace (written by jev-e2e-runner)
            ├── e2e-qa-report.md        # Written later by e2e-runner / jev-e2e-runner
            ├── e2e-qa-report.docx      # Written later by e2e-runner / jev-e2e-runner (with embedded PNGs)
            └── screenshots/            # Written later by e2e-runner / jev-e2e-runner
```

---

## 2. Medium-Model Executability Bar

Write every checklist as **self-contained, deterministic instructions** — assume the runner has
zero prior conversation history and will NOT guess missing values:

| Never write | Always write |
|---|---|
| "Log in as a manager" | "Log in at `http://localhost:8018/login` as `mega.sutjiono@premiro.com` / `p@ssw0rd` (`bank` Manager)" |
| "Fill valid form data and save" | Exact required field labels + concrete verified values (`Insured: IBK-EMPL`, `AE: MIT00`, `Brokerage: 15%`, upload `qa_sample.pdf`) |
| "Call the API endpoint" | Full copy-pasteable JSON payload with verified master codes + exact Swagger endpoint name |
| "Verify it is blocked" | Exact expected HTTP status (`403` / `422`) AND exact error message substring |
| "Check DB values" | Copy-pasteable terminal command (`docker exec ... php artisan tinker --execute='...'` or `psql`) + exact column names & expected values (including real enum ints/strings!) |
| "Take a screenshot" | Explicit **Screenshot Checkpoint** stating what elements, badges, or responses must be visible in viewport + target filename `screenshots/tc_...png` |

---

## 3. Mandatory Sections in `e2e-checklist.md`

```markdown
# E2E QA Checklist — <Plan Title> (<Phase Name>)

> **Project**: `<project_name>`  
> **Plan**: `<plan_name>`  
> **Phase**: `<phase_name>` (Tasks `T-01`–`T-04`)  
> **Branch**: `<git-branch>`  
> **WEB URL**: `http://localhost:<port>`  
> **Swagger / API URL**: `http://localhost:<port>/api/documentation` *(omit if N/A)*

---

## 0. Pre-Flight Setup

1. **Git branch check**: Confirm workspace is on `<git-branch>`.
2. **Cache / build refresh**:
   ```bash
   <exact cache-clear / build command>
   ```
3. **Prerequisite services**: List every required dev server / sidecar container & port.
4. **API Auth token** *(if Swagger/API tested)*: Exact one-line command to mint a Bearer token.
5. **Upload test files** *(if forms upload files)*: Exact filename & format (e.g., minimal valid PDF `qa_closing_file.pdf`).

### Test Accounts

| Role Needed | Email | Password | Team / Scope |
|---|---|---|---|
| Owning Team Manager | `manager@example.com` | `<verified-password>` | `team-a (manager)` |
| Owning Team Staff | `staff@example.com` | `<verified-password>` | `team-a (staff)` |

### Verified Master / Seed Data

Exact codes/UUIDs confirmed present in local DB so payloads never hit FK/404 errors.

---

## Suite 1 — <Capability Name> (`T-01`)

### TC-1A-1 — <Atomic Scenario Title> `[jev]`
- **Execution Mode**: `jev` (`web`) *(use `[browser]` / `browser_only` for visual PDF, canvas, or manual SSO/CAPTCHA cases)*
- **Role / Auth**: `<email>` / `<password>` (`<role>`)
- **Start URL**: `http://localhost:<port>/<exact-path>`
- **Steps**:
  1. [ ] Exact click / input / selection step with concrete values.
  2. [ ] Exact submit / modal confirm / `page.reload()` step.
- **Expected UI**:
  - [ ] Exact visible text, badge, input value, disabled state, hidden/visible buttons, or zero requests to `<url>`.
- **Expected DB / Backend** *(when applicable)*:
  - [ ] Exact command & expected column values.
- **Screenshot Checkpoint**: Scroll so `<exact UI elements>` are visible together; save as `screenshots/tc_1a_1_<slug>.png`.

### TC-1B-1 — <API / Negative Case Title> `[jev]`
- **Execution Mode**: `jev` (`api`) — executed directly via HTTP in `jev-e2e-runner` (or Swagger UI in full `/browser` mode)
- **Endpoint**: `POST /api/...`
- **Description**: One-line summary of the endpoint contract being verified.
- **Payload**:
  ```json
  { "exact": "copy-pasteable payload" }
  ```
- **Expected**:
  - [ ] HTTP `<201|200|422|403>` with exact JSON field assertions or error substring.
- **Evidence Checkpoint**: Swagger-style API Evidence Card (`screenshots/tc_1b_1_<slug>.png` with API description, payload, and response result) or Swagger Server Response screenshot when run in full `/browser` mode.

---

## Quick DB Inspection Helper

Copy-pasteable terminal snippet inspecting the phase's primary models/tables.

---

## Expected QA Report Output (For Executing Agent / `/e2e-runner`)

When executing this checklist, produce in this same phase folder (`<phase_dir>`):
1. `screenshots/<tc_id>_<slug>.png` — one host-verified screenshot per TC checkpoint.
2. `e2e-qa-report.md` — Executive Summary table, `[!CAUTION]`/`[!WARNING]` defect callouts with
   exact `file:line` root causes (do not patch code mid-QA), a **Console, Network & UI Hygiene
   Findings (Non-Blocking, Fixable)** table (HUD console errors, unexpected `>= 400` requests,
   untranslated dotted i18n keys, broken images), and per-TC PASS/FAIL/PARTIAL results with
   embedded screenshots.
3. `e2e-qa-report.docx` — generated via:
   ```bash
   python3 "$REAL_HOME/.dotfiles/agents-skills/skills/e2e-checklist/scripts/md_to_docx.py" \
     "<phase_dir>/e2e-qa-report.md" "<phase_dir>/e2e-qa-report.docx"
   ```
```

---

## 4. Mandatory `.docx` Conversion Check

Always convert `<phase_dir>/e2e-checklist.md` to `<phase_dir>/e2e-checklist.docx` immediately
after writing it, and confirm the script prints `OK: wrote <phase_dir>/e2e-checklist.docx (...)`.
