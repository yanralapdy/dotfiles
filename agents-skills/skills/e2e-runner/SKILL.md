---
name: e2e-runner
description: >
  Interactively selects an E2E test checklist (project, plan, phase), executes every test
  case directly in the browser with host-verified screenshots and DB/API checks, and writes
  dual Markdown and Word (.docx) QA reports with embedded screenshots. Use when the user
  invokes /e2e-runner, says "run e2e tests", "run the e2e checklist", "test this checklist
  in the browser", "run browser QA", or wants an E2E QA report with screenshots.
---

# E2E Runner

Runs agent-executable E2E checklists directly in the browser, verifies every UI, API, and DB
assertion, and produces a portable QA report in both `.md` and `.docx` with embedded screenshots.

## Reference files — read on demand

| File | When to read |
|---|---|
| `references/execution-protocol.md` | Before starting execution (Step 1–3, including Hybrid Fast Mode) |
| `references/report-template.md` | Before writing the QA report (Step 4, including API Evidence format) |
| `../jev-e2e-runner/SKILL.md` | When running Hybrid Fast Mode against `e2e-jev.json` |
| `../e2e-checklist/SKILL.md` | If no checklist exists yet (run `/e2e-checklist` first) |
| `EXAMPLES.md` | Concrete gold-standard checklist + QA report example |
| `scripts/md_to_docx.py` | Zero-dependency Markdown → `.docx` converter (symlinked from `e2e-checklist`) |

---

## Step 1 — Locate an existing checklist (interactive at start)

Resolve real host home first: if `$HOME` matches `*/.antigravity-profiles/*`, set
`REAL_HOME="${HOME%/.antigravity-profiles/*}"`; otherwise `REAL_HOME="$HOME"`.

- **If the user already passed a direct `.md` checklist path** → verify it exists and jump to Step 2.
- **Otherwise, ALWAYS run these interactive `ask_question` prompts at the beginning (one per level)**:
  1. **Where to look for projects (`<e2e_root>`)**: Confirm default `$REAL_HOME/brain-dump/e2e`
     (Recommended) or let the user provide another directory.
  2. **Choose the project**: List existing project directories inside `<e2e_root>`.
  3. **Choose the plan / feature**: List existing plan directories inside `<e2e_root>/<project_name>`
     *(if `<project_name>` directly holds phase folders containing checklists, skip straight to 4)*.
  4. **Choose the phase**: List existing phase directories inside `<e2e_root>/<project_name>/<plan_name>`
     (annotating which ones already have an E2E checklist `.md`).
  5. **Load existing checklist & select execution mode**: Auto-select `e2e-checklist.md` (or the
     sole non-report `*.md` file) in `<phase_dir>`. Check whether `<phase_dir>/e2e-jev.json` exists:
     - **If `e2e-jev.json` exists**: offer **Hybrid Fast Mode (Recommended)** (`jev-e2e-runner` for
       all `mode: "jev"` web + HTTP API TCs, then `/browser` ONLY for `browser_only` and
       `UNCERTAIN` escalations) vs **Full `/browser` Mode** (all TCs in `/browser`).
     - **If only `e2e-checklist.md` exists**: run Full `/browser` Mode (or offer to compile
       `e2e-jev.json` via `/jev-e2e-checklist` first if the user wants Hybrid Fast Mode).

`e2e-runner` never invents a checklist on the fly. If any level is empty or `<phase_dir>` has no
checklist `.md`, report the exact path checked and tell the user to create one via `/e2e-checklist` first.

---

## Step 2 — Pre-flight setup

Read `references/execution-protocol.md` and the checklist's Pre-Flight section before launching
the browser. Complete all setup items:
- Confirm target git branch (never switch branches or stash uncommitted work without permission).
- Clear framework caches / verify prerequisite containers or services if specified.
- Verify dev test accounts/passwords and mint API/Bearer tokens when Swagger/API suites exist.
- Stage any required upload files into `<Artifact Directory Path>/browser_sandbox/uploads/<filename>`.

---

## Step 3 — Execute every test case (Hybrid Fast Mode or Full `/browser`)

- **Hybrid Fast Mode (`e2e-jev.json` present)**:
  1. Run `jev-e2e-runner`'s `scripts/run_jev_e2e.py "<phase_dir>/e2e-jev.json"` first to execute all
     `mode: "jev"` web TCs (Playwright + Jev System One) and API TCs (direct HTTP + Swagger-style
     API evidence cards).
  2. Read `<phase_dir>/jev-results.json`: run `/browser` (`Model: "flash"`) **only** for
     `PENDING_BROWSER` (`mode: "browser_only"`) and `UNCERTAIN` TCs.
  3. For any `FAIL` TC from Jev or `/browser`: inspect the screenshot via `read_file`, pinpoint the
     read-only `file:line` root cause (do **not** edit app code mid-QA), and merge all Jev +
     `/browser` results into one unified report in Step 4.
- **Full `/browser` Mode**:
  - Delegate all WEB UI and Swagger UI flows directly to the `browser` subagent (`Model: "flash"`
    unless requested). Never replace UI or Swagger steps with `curl` or headless scripts.
  - Run **one focused test case / screenshot checkpoint per turn** (`send_message` on the same open
    subagent) so every TC receives its own host-verified `latest_screenshot` in `BROWSER_HOST_FACTS`.
  - After each turn: visually inspect `latest_screenshot` via `read_file`, copy it to
    `<phase_dir>/screenshots/<tc_id>_<slug>.png`, and run any DB or forced-`403`/`422` backend checks
    required by that TC.
- On every run (both modes): capture non-blocking console/network/i18n/broken-image hygiene findings
  and clean up any temporary synthetic guard fixtures created during negative testing.

---

## Step 4 — Write dual QA reports (`.md` + `.docx`)

Read `references/report-template.md`, then write into `<phase_dir>` (the same phase folder):

1. `<phase_dir>/screenshots/<tc_id>_<slug>.png` — all host-verified screenshots.
2. `<phase_dir>/e2e-qa-report.md` — full report referencing `screenshots/<tc_id>_<slug>.png`.
3. `<phase_dir>/e2e-qa-report.docx` — run:
   ```bash
   python3 "$REAL_HOME/.dotfiles/agents-skills/skills/e2e-runner/scripts/md_to_docx.py" \
     "<phase_dir>/e2e-qa-report.md" "<phase_dir>/e2e-qa-report.docx"
   ```
4. If running inside Antigravity, also write an artifact copy (`<Artifact Directory Path>/e2e_qa_report.md`)
   embedding the host-verified `BROWSER_HOST_FACTS` absolute paths so screenshots render inline.

Finish by pointing the user to the report paths and highlighting only failures, spec mismatches,
or decisions requiring their input.
