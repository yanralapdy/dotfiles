---
name: jev-e2e-runner
description: >
  Executes Jev-runnable E2E test cases from e2e-jev.json using local Playwright Chromium,
  direct HTTP API calls with Swagger-style visual evidence cards, and TypeSafe Jev System One
  parallel assertions (JEV_API_KEY with automatic OpenRouter fallback), writing dual Markdown
  and Word (.docx) QA reports with screenshots. Use when the user invokes /jev-e2e-runner,
  says "run jev e2e", "execute e2e-jev.json", "fast e2e with jev", or when e2e-runner invokes
  Hybrid Fast Mode.
---

# Jev E2E Runner

Runs `mode: "jev"` test cases in `e2e-jev.json` at Playwright + Jev System One speed, captures
screenshots and Swagger-style API evidence cards, flags `FAIL`/`UNCERTAIN`/`browser_only` TCs for
escalation, and produces `e2e-qa-report.md` + `e2e-qa-report.docx`.

## Reference files — read on demand

| File | When to read |
|---|---|
| `references/runner-protocol.md` | Provider precedence, confidence thresholds, CLI flags, and triage rules |
| `scripts/run_jev_e2e.py` | Main Playwright + HTTP + Jev System One test runner |
| `scripts/md_to_docx.py` | Zero-dependency Markdown → `.docx` converter (symlinked from `e2e-checklist`) |
| `../jev-e2e-checklist/SKILL.md` | If `e2e-jev.json` does not exist yet in `<phase_dir>` |

---

## Step 1 — Locate `e2e-jev.json`

Resolve real host home first: if `$HOME` matches `*/.antigravity-profiles/*`, set
`REAL_HOME="${HOME%/.antigravity-profiles/*}"`; otherwise `REAL_HOME="$HOME"`.

- **If given a direct `e2e-jev.json` path (or called from `e2e-runner`)** → verify it exists and
  jump to Step 2.
- **Otherwise**, run interactive `ask_question` pickers one level at a time:
  1. `<e2e_root>` — default `$REAL_HOME/brain-dump/e2e` (Recommended).
  2. `<project_name>` — existing project directories inside `<e2e_root>`.
  3. `<plan_name>` — existing plan directories (skip if `<project_name>` directly holds phases).
  4. `<phase_name>` — phase directories (annotating which contain `e2e-jev.json` or `e2e-checklist.md`).

If `<phase_dir>/e2e-jev.json` is missing:
- If `e2e-checklist.md` exists, offer to compile it via `/jev-e2e-checklist` first.
- Otherwise stop and instruct the user to run `/e2e-checklist` first.

---

## Step 2 — Validate & run `run_jev_e2e.py`

Read `references/runner-protocol.md` for flags and provider precedence (`JEV_API_KEY` →
`TYPESAFE_API_KEY` → `OPENROUTER_API_KEY` fallback).

1. Validate the plan:
   ```bash
   REAL_HOME="${HOME%/.antigravity-profiles/*}"
   python3 "$REAL_HOME/.dotfiles/agents-skills/skills/jev-e2e-checklist/scripts/validate_jev_plan.py" \
     "<phase_dir>/e2e-jev.json"
   ```
2. Check git branch safety if `preflight.branch_check` is set (never silently switch branches or
   stash uncommitted changes).
3. Execute all Jev-able TCs in one shot:
   ```bash
   REAL_HOME="${HOME%/.antigravity-profiles/*}"
   python3 "$REAL_HOME/.dotfiles/agents-skills/skills/jev-e2e-runner/scripts/run_jev_e2e.py" \
     "<phase_dir>/e2e-jev.json"
   ```
   Optional flags: `--headed`, `--tc TC-1A-1,TC-1B-1`, `--suite suite-1`,
   `--provider auto|typesafe|openrouter`, `--api-evidence card|markdown|both`, `--no-jev`.

---

## Step 3 — Inspect failures, uncertain verdicts & escalations

Read `<phase_dir>/jev-results.json`:
- **Confirmed `FAIL`**: Inspect the failing screenshot via `read_file`, trace the exact `file:line`
  root cause read-only (never edit app code mid-QA), and append the root cause into
  `<phase_dir>/e2e-qa-report.md` (then regenerate `e2e-qa-report.docx`).
- **`UNCERTAIN` (Jev probability in `(0.15, 0.85)`)**: Inspect the saved screenshot directly via
  `read_file` (or re-verify in `/browser`) to issue a final `PASS`/`FAIL` verdict.
- **`PENDING_BROWSER` (`mode: "browser_only"`)**: Report the exact remaining TC IDs and note they
  can be completed via `/e2e-runner` (which merges them into the same report).

---

## Step 4 — Verify outputs & hand off

Confirm all deliverables exist in `<phase_dir>`:
- `screenshots/*.png` (web screenshots + Swagger-style API evidence cards)
- `jev-results.json`
- `e2e-qa-report.md` and `e2e-qa-report.docx`

Link the report files, summarize pass/fail/uncertain/pending counts + total runtime & Jev cost,
and highlight only confirmed defects (`file:line`) or escalated TCs.
