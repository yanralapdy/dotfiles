# E2E QA Report Template & Dual Output Rules

Modeled on verified production QA reports. Produce **both** `<phase_dir>/e2e-qa-report.md` and
`<phase_dir>/e2e-qa-report.docx` (plus an Antigravity artifact copy when running in Antigravity).

---

## 1. Required Report Structure

```markdown
# E2E QA Execution Report — <Feature / Phase Title>

- **Checklist Source**: [e2e-checklist.md](e2e-checklist.md)
- **Project / Plan / Phase**: `<project_name>` / `<plan_name>` / `<phase_name>`
- **Branch Tested**: `<git-branch>`
- **Target Origin**: `http://localhost:<port>` (WEB UI & Swagger UI `/api/documentation`)
- **Execution Date**: `<YYYY-MM-DD>`
- **Execution Engine**: `Hybrid Fast Mode (jev-e2e-runner + /browser)` *(or `Full /browser`)* — include runtime & Jev telemetry (`provider`, `calls`, `avg latency`, `est. USD cost`) when Jev ran.
- **Pre-Flight Notes**: Concise summary of cache clears, started dependency containers, and auth setup.

---

## Executive Summary

| Suite | Scope | Overall Result | Key Findings |
|---|---|---|---|
| **Suite 1** | <Short scope (`T-XX`)> | **PASS** (N/N) | One-line factual summary of what passed. |
| **Suite 2** | <Short scope (`T-XX`)> | **FAIL (1 UI Bug)** (M/N) | What passed + concise failure summary. |
| **Suite 3** | <Short scope (`T-XX`)> | **PARTIAL (1 DB Gap)** (M/N) | What passed + concise discrepancy summary. |

> [!CAUTION]
> **Defect 1 (Confirmed Bug — TC-XX-X):**
> State observed behavior, expected behavior, and exact read-only root cause (`file:line`).

> [!WARNING]
> **Defect 2 (Spec / DB Discrepancy — TC-XX-X):**
> State checklist expectation vs observed DB/API value and exact `file:line`.

> [!NOTE]
> **Minor UI / Console Observations (Non-Blocking):**
> Summarize non-blocking visual defects and count of fixable console warnings/errors detailed in the
> Console Findings section below (omit if none observed).

---

## Console Warnings & Errors (Non-Blocking, Fixable)

Include this section in every report. If none were observed across all suites, write
`No fixable console warnings or errors observed.` Otherwise list deduplicated fixable entries
(excluding intentional negative-test `403`/`422` responses and HMR/dev noise):

| Severity | TC(s) / Route | Console Message | Suggested Fix / Likely Source |
|---|---|---|---|
| `Warning` | `TC-3-1`, `TC-3-2` (`/transaction/closings/edit/...`) | `[intlify] Not found 'transaction.Rows are fully editable...' key in 'en' locale.` | Add missing key in `resources/js/i18n/transaction/en.ts` or fix `$t()` call |
| `Error` | `TC-1A-2` (`/transaction/closings/edit/...`) | `Uncaught TypeError: Cannot read properties of null ...` | Guard nullable field in component watcher |

---

## Suite 1 — <Suite Title>

### TC-1A-1 — <Test Case Title> — **PASS**
- **Account / Auth**: `<email>` (`<role>`)
- **URL / Endpoint**: `<exact URL or HTTP method + path>`
- **Target Records**: `<IDs / UUIDs / Numbers created or tested>`
- **Verified**:
  - Bullet list of exact observed UI, network, HTTP status, JSON, and DB assertions.

![TC-1A-1 Descriptive Caption](screenshots/tc_1a_1_slug.png)

### TC-1B-1 — <API Test Case Title> — **PASS**
- **Account / Auth**: `<email>` (`Bearer` token)
- **Endpoint**: `POST http://localhost:<port>/api/...` → HTTP `201 Created` (`42 ms`)
- **Description**: Concise description of the API contract verified.
- **Verified**:
  - Bullet list of HTTP status, JSON field assertions, and DB checks.

![TC-1B-1 API Exchange Card (Swagger-Style Description, Payload & Response)](screenshots/tc_1b_1_slug.png)

*(When `--api-evidence markdown` or `both` is used, include a compact Method/Endpoint/Status/Latency
table plus fenced `json` Request Payload and Response Result blocks alongside or in place of the PNG card.)*

### TC-4A-3 — <Failing Test Case Title> — **FAIL (Frontend UI Bug)**
- **Account / Auth**: `<email>`
- **Workflow Result**: What succeeded before the failing assertion + backend guard check.
- **UI Failure**: Exact failing assertion, element count, and root cause (`file:line`).

![TC-4A-3 FAIL Descriptive Caption](screenshots/tc_4a_3_slug_FAIL.png)
```

---

## 2. Image Path Rules (Two Targets)

| Output File | Image Path Format | Why |
|---|---|---|
| `<phase_dir>/e2e-qa-report.md` | Relative: `![Caption](screenshots/tc_1a_1_slug.png)` | Portable in Obsidian, Git, VS Code, AND resolved automatically by `md_to_docx.py` into `<phase_dir>/e2e-qa-report.docx`! |
| `<Artifact Directory Path>/e2e_qa_report.md` *(Antigravity inline artifact)* | Absolute `BROWSER_HOST_FACTS` path: `![Caption](/abs/.../browser_evidence/<id>/final_step_N.png)` | Renders inline in Antigravity UI and cites verbatim host-verified screenshot paths. |

---

## 3. Generating `.docx` & Validation

Run from shell using `REAL_HOME`:
```bash
REAL_HOME="${HOME%/.antigravity-profiles/*}"
python3 "$REAL_HOME/.dotfiles/agents-skills/skills/e2e-runner/scripts/md_to_docx.py" \
  "<phase_dir>/e2e-qa-report.md" "<phase_dir>/e2e-qa-report.docx"
```

Confirm the output line reports:
- `OK: wrote <phase_dir>/e2e-qa-report.docx (<N> blocks, <M> embedded images)`
- `<M>` equals the exact number of `![...]` screenshots in `e2e-qa-report.md` (zero missing images!).

---

## 4. Final Chat Response Format

Do NOT duplicate the whole report in chat. Provide:
1. Clickable links to `<phase_dir>/e2e-qa-report.md`, `<phase_dir>/e2e-qa-report.docx`, and the Antigravity artifact copy (if created).
2. One-line pass/fail rollup across suites.
3. Highlighted list of **only** confirmed bugs, spec mismatches, and open decisions needing user input — with exact `file:line` links.
