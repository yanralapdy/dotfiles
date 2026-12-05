---
name: e2e-checklist
description: >
  Generates detailed, deterministic E2E browser QA checklists in both Markdown (.md) and
  Word (.docx) from an active builder session or completed plan phase, structured so even
  a medium-thinking model (e.g., Gemini 4 Hydrogen medium) can execute every test case and
  produce a full QA report without guessing. Use when the user invokes /e2e-checklist, says
  "create e2e checklist", "write e2e test cases", "generate e2e checklist for this feature",
  "write qa runbook", or when plan-executor / plan-branch-executor completes a phase.
---

# E2E Checklist Writer

Builds deterministic, copy-paste-ready E2E checklists (`e2e-checklist.md` + `e2e-checklist.docx`)
from an already-running builder session or a completed plan phase.

## Reference files — read on demand

| File | When to read |
|---|---|
| `references/builder-discovery.md` | Step 2 — extracting routes, payloads, accounts, and DB checks from live code |
| `references/checklist-standard.md` | Step 3 — medium-model executability bar, `[jev]`/`[browser]` tags, and report contract |
| `EXAMPLES.md` | Concrete gold-standard checklist example |
| `scripts/md_to_docx.py` | Zero-dependency Markdown → `.docx` converter |
| `../jev-e2e-checklist/SKILL.md` | Step 5 — compiling `e2e-checklist.md` into executable `e2e-jev.json` |

---

## Step 1 — Resolve E2E folder interactively

Resolve real host home first: if `$HOME` matches `*/.antigravity-profiles/*`, set
`REAL_HOME="${HOME%/.antigravity-profiles/*}"`; otherwise `REAL_HOME="$HOME"`.

Unless a caller (`plan-executor` / `plan-branch-executor`) already passed confirmed values, ask
sequentially with `ask_question`:

1. **Where to look for projects (`<e2e_root>`)**: Offer default `$REAL_HOME/brain-dump/e2e`
   (Recommended) or a custom path.
2. **Project (`<project_name>`)**: List existing directories in `<e2e_root>` (plus suggest the
   current workspace repo folder name / active plan's project name if not yet present). Let the
   user pick one or enter a new project name.
3. **Plan / Feature (`<plan_name>`)**: List existing directories in `<e2e_root>/<project_name>`,
   putting the active `plan_name` (from the current plan directory or git feature branch slug)
   first as `(Recommended)` so the user can reuse it, pick an existing plan, or enter a new one.
4. **Phase (`<phase_name>`)**: List existing directories in
   `<e2e_root>/<project_name>/<plan_name>` (plus suggest a kebab-case phase slug derived from the
   current phase or completed scope, e.g., `phase-1-cancel-and-locks` or `all-suites`). Let the
   user pick an existing phase folder or write a new phase name.

Target folder (create if missing):
```
<e2e_root>/<project_name>/<plan_name>/<phase_name>/
├── e2e-checklist.md
├── e2e-checklist.docx
└── e2e-jev.json        # Optional — compiled via /jev-e2e-checklist (Step 5)
```

---

## Step 2 — Audit what was built (zero guessing)

Read `references/builder-discovery.md` and inspect the actual workspace state before writing:
- Check `git branch --show-current`, recent commits / `git diff` for the phase, touched routes,
  controllers, DTOs/validators, migrations, policies, and frontend pages/components.
- Verify real local dev URLs, test account emails & passwords, API auth token command, master/seed
  codes, prerequisite local services (e.g., Vite, PDF service, Redis), and any required upload files.

Never invent fake accounts, unverified master codes, or placeholder payloads.

---

## Step 3 — Write `e2e-checklist.md` (Medium-Model Bar)

Read `references/checklist-standard.md` and write `<phase_dir>/e2e-checklist.md` so even a
**Gemini 4 Hydrogen medium-thinking** agent can execute every test case end-to-end without
guessing and produce a full `/e2e-runner` QA report:
- Pre-Flight Setup (branch check, cache clear, prerequisite services, accounts table with passwords,
  API token command, upload files, verified master codes).
- Numbered Suites & atomic Test Cases (`TC-1A-1`, `TC-1B-1`, …) with exact Role/Auth, Start URL,
  **Execution Tag** (`[jev]` for Playwright/HTTP + Jev System One, or `[browser]` for visual/manual
  `/browser`-only flows), exact UI labels & values, copy-pasteable JSON payloads, exact expected UI
  + HTTP status + error substrings + DB column assertions, and an explicit **Screenshot Checkpoint**
  per TC (or API Evidence Card for API TCs).
- Non-blocking console/network/missing-i18n check reminder + Quick DB Inspection Helper +
  Expected QA Report Output block (`e2e-qa-report.md`, `e2e-qa-report.docx`, `screenshots/`).

---

## Step 4 — Generate `e2e-checklist.docx` & optional `e2e-jev.json`

Convert and verify:
```bash
python3 "$REAL_HOME/.dotfiles/agents-skills/skills/e2e-checklist/scripts/md_to_docx.py" \
  "<phase_dir>/e2e-checklist.md" "<phase_dir>/e2e-checklist.docx"
```

If the user requested Jev output (or confirms wanting fast Jev execution), follow
`../jev-e2e-checklist/SKILL.md` Steps 2–4 to also compile and validate `<phase_dir>/e2e-jev.json`
from `<phase_dir>/e2e-checklist.md`.

Confirm `OK: wrote ...e2e-checklist.docx` (and `OK: valid e2e-jev.json` when generated), link all
generated files, and note they can run via `/jev-e2e-runner` (fast Jev-only) or `/e2e-runner`
(Hybrid Fast Mode when `e2e-jev.json` exists, or full `/browser`).
