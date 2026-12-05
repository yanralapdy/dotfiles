---
name: jev-e2e-checklist
description: >
  Compiles an E2E checklist (e2e-checklist.md) or active builder phase into an executable
  e2e-jev.json test plan for jev-e2e-runner, classifying each test case as Jev-runnable
  (Playwright + HTTP API + Jev System One assertions) or browser-only. Use when the user
  invokes /jev-e2e-checklist, says "create jev e2e json", "convert checklist to jev",
  "generate e2e-jev.json", or when e2e-checklist chains into Jev plan generation.
---

# Jev E2E Checklist Compiler

Compiles deterministic Markdown QA checklists (`e2e-checklist.md`) into machine-executable
`e2e-jev.json` plans for `/jev-e2e-runner` and Hybrid Fast Mode in `/e2e-runner`.

## Reference files — read on demand

| File | When to read |
|---|---|
| `references/jev-schema.md` | Before writing `e2e-jev.json` — exact v1 schema, actions, assertions, and classification rules |
| `EXAMPLES.md` | Concrete multi-suite `e2e-jev.json` (Web form + HTTP API + DB checks + browser-only split) |
| `scripts/validate_jev_plan.py` | Zero-dependency schema & integrity validator (run after writing `e2e-jev.json`) |

---

## Step 1 — Resolve target phase directory

Resolve real host home first: if `$HOME` matches `*/.antigravity-profiles/*`, set
`REAL_HOME="${HOME%/.antigravity-profiles/*}"`; otherwise `REAL_HOME="$HOME"`.

- **If called from `e2e-checklist` or given a direct `e2e-checklist.md` path** → use its parent
  `<phase_dir>` immediately.
- **Otherwise**, run interactive `ask_question` pickers one level at a time:
  1. `<e2e_root>` — default `$REAL_HOME/brain-dump/e2e` (Recommended).
  2. `<project_name>` — existing project directories inside `<e2e_root>`.
  3. `<plan_name>` — existing plan directories (skip if `<project_name>` directly holds phases).
  4. `<phase_name>` — phase directories (annotating which contain `e2e-checklist.md`).

If `<phase_dir>/e2e-checklist.md` does not exist, stop and tell the user to run `/e2e-checklist`
first (or provide the checklist path).

---

## Step 2 — Classify every test case (`jev` vs `browser_only`)

Read `references/jev-schema.md` and the full `<phase_dir>/e2e-checklist.md`, then classify every
atomic `TC-*`:

- **`mode: "jev"` (`kind: "web"`)** — Standard browser flows: login, navigation, form inputs,
  selects/comboboxes, uploads, button clicks, modals, reloads, visibility/disabled checks,
  console/network silence, and semantic UI assertions evaluated via Jev `noul`/`choice`.
- **`mode: "jev"` (`kind: "api"`)** — All REST / Swagger API cases (happy paths + `403`/`422`
  negative checks): execute directly via HTTP inside `jev-e2e-runner` and render Swagger-style
  API evidence cards (description, payload, response) in the report.
- **`mode: "browser_only"`** — Reserve strictly for cases Playwright + Jev cannot reliably verify:
  multi-page PDF visual layout inspection, canvas/drag-and-drop geometry, CAPTCHA/SSO/2FA prompts,
  or cases explicitly requesting live Swagger UI browser interaction.

Never force a flaky flow into `jev`; tag it `browser_only` with a clear `reason` so `/e2e-runner`
routes it to `/browser`.

---

## Step 3 — Compile `<phase_dir>/e2e-jev.json`

Translate every TC strictly from verified facts in `e2e-checklist.md` and the live codebase
(zero invented credentials, routes, or master codes):

1. Populate `preflight` (git branch, cache-clear commands, `token_command` for `{{API_TOKEN}}`,
   `upload_files`, `accounts`, and `login_flow`).
2. Keep **exact checks deterministic** (`status`, `json_path`, `no_network_match`, `url_contains`,
   `db_checks`) — never ask Jev to verify exact DB columns, math, or HTTP codes.
3. Put **UI semantic checks** in `assertions.jev` (`noul` with `expect: true|false`, or `choice`
   / `score`) so Jev evaluates all UI checks for a TC in **one parallel call**.
4. Prefer real CSS/label `selector` + human-readable `target` with `jev_fallback: true` so
   Playwright runs at 0ms AI cost when selectors match and falls back to Jev `choice` only when
   markup drifts.
5. Chain dynamic IDs across TCs using `capture` (`{{VAR_NAME}}`) instead of hardcoded stale IDs.
6. Set a `screenshot` checkpoint for every `web` TC and `render_api_card: true` for every `api` TC.

---

## Step 4 — Validate & hand off

Run the validator and confirm zero errors:
```bash
REAL_HOME="${HOME%/.antigravity-profiles/*}"
python3 "$REAL_HOME/.dotfiles/agents-skills/skills/jev-e2e-checklist/scripts/validate_jev_plan.py" \
  "<phase_dir>/e2e-jev.json"
```

Report the exact link to `<phase_dir>/e2e-jev.json`, the split count (`N` web-jev, `M` api-jev,
`K` browser-only), and note they can run it via `/jev-e2e-runner` (fast Jev-only) or `/e2e-runner`
(Hybrid Fast Mode: Jev first + `/browser` for `browser_only` and escalations).
