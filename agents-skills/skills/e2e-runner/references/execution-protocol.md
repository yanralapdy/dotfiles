# E2E Browser Execution Protocol

How `e2e-runner` executes every test case reliably, verifies evidence against host facts,
handles environment blockers, and triages real defects.

---

## 1. Interactive Checklist Selection (Step 1)

Resolve `REAL_HOME`:
```bash
REAL_HOME="${HOME%/.antigravity-profiles/*}"
```
Always use `$REAL_HOME` (never bare `~` inside `~/.antigravity-profiles/*`) when inspecting
`brain-dump/e2e`.

When the user does not supply a direct `.md` file path, **always** run this startup interactive
picker using `ask_question` (one question at a time so options are populated from real folders):

1. **Where to look for projects (`<e2e_root>`)**: Ask whether to use `$REAL_HOME/brain-dump/e2e`
   (Recommended) or a custom root path.
2. **Choose the project**: Run `ls -1 <e2e_root>` (directories only, ignoring hidden files). Present
   existing projects as `ask_question` options. If none exist, stop and suggest `/e2e-checklist`.
3. **Choose the plan / feature**: List subdirectories of `<e2e_root>/<project>`. If those
   subdirectories directly contain checklist `.md` files (2-level `<project>/<phase>` layout),
   treat them as phases and skip straight to Step 4; otherwise present plans as `ask_question` options.
4. **Choose the phase**: List subdirectories of `<e2e_root>/<project>/<plan>` (showing which phases
   already contain a non-report checklist `.md`, e.g., `all-suites (e2e-checklist.md)`). Present as
   `ask_question` options.
5. **Load existing checklist `.md`**: Look for `e2e-checklist.md` first, then any `*.md` not
   matching `*report*.md`.
   - Exactly one match → load it automatically and announce its path.
   - Multiple matches → ask via `ask_question`.
   - Zero matches → **stop** (never fabricate a checklist inside `e2e-runner`) and tell the user to
     run `/e2e-checklist` first to generate one in `<phase_dir>`.

---

## 2. Pre-Flight Verification (Step 2)

Before invoking the `browser` subagent:
1. Read the entire checklist `.md` and map out every atomic `TC-*` checkpoint.
2. Check git branch (`git branch --show-current`) if the checklist specifies a branch. If the
   workspace is on a different branch with uncommitted work, **stop and ask** — never `checkout`
   or `stash` user work silently.
3. Run the checklist's cache-clear / setup commands (e.g., `docker exec ... php artisan optimize:clear`).
4. Verify test accounts & passwords exist in the local DB, and mint any Sanctum/API Bearer token
   required for Swagger UI.
5. Verify master/seed codes used in payloads exist in DB so browser turns never fail on typos.
6. If any TC uploads a file: generate a valid sample file in `<Artifact Directory Path>/scratch/<filename>`
   and copy it into `<Artifact Directory Path>/browser_sandbox/uploads/<filename>` before every
   turn that uploads a file (uploads are wiped automatically on subagent turn exit).
7. Create `<phase_dir>/screenshots/` ready for verified copies.

---

## 3. Hybrid Fast Mode (`e2e-jev.json` Present)

When `<phase_dir>/e2e-jev.json` exists and the user selects **Hybrid Fast Mode**:

1. Run `jev-e2e-runner` for all `mode: "jev"` TCs in a single fast pass:
   ```bash
   REAL_HOME="${HOME%/.antigravity-profiles/*}"
   python3 "$REAL_HOME/.dotfiles/agents-skills/skills/jev-e2e-runner/scripts/run_jev_e2e.py" \
     "<phase_dir>/e2e-jev.json"
   ```
   - Web TCs run via local Playwright Chromium (cached per-role sessions + parallel Jev assertions).
   - API TCs run via direct HTTP and generate Swagger-style visual API evidence cards
     (`screenshots/<tc_id>_<slug>.png`) showing description, payload, status, latency, and response.
   - Provider precedence: `JEV_API_KEY` / `TYPESAFE_API_KEY` (TypeSafe direct) → automatic fallback
     to `OPENROUTER_API_KEY`.
2. Read `<phase_dir>/jev-results.json` and inspect `escalations`:
   - **`escalations.pending_browser`**: Execute ONLY these TCs in the `/browser` subagent using
     Section 4 discipline below (one TC per turn, host-verified screenshots copied to `screenshots/`).
   - **`escalations.uncertain`**: Inspect the saved screenshot in `<phase_dir>/screenshots/` via
     `read_file`; if still ambiguous, re-run that single TC in `/browser` to finalize `PASS`/`FAIL`.
   - **`escalations.failed`**: Inspect the saved failing screenshot via `read_file` and pinpoint
     the exact read-only `file:line` root cause (never edit application code mid-QA).
3. Merge all Jev results + `/browser` results + `file:line` root causes into the single unified
   `<phase_dir>/e2e-qa-report.md` and regenerate `<phase_dir>/e2e-qa-report.docx`.

---

## 4. Browser Subagent Discipline (Full `/browser` Mode & Hybrid Escalations)

### One TC / Screenshot Checkpoint Per Turn
- Launch `browser` subagent with `Model: "flash"` (unless the user explicitly requested another model).
- Keep the browser subagent **alive** across turns and continue with `send_message` so cookies,
  logged-in sessions, and open Swagger UI tabs persist cleanly (keep WEB app in one tab and
  Swagger UI authorized in a second tab).
- End **every** turn on a single clear **Screenshot Checkpoint** so `BROWSER_HOST_FACTS` delivers
  a dedicated, host-verified `latest_screenshot` for that exact TC.
- Never kill an idle browser subagent; only spawn a fresh `browser` subagent (same `Model: "flash"`)
  if the previous subagent entered `state: "errored"`.

### Host-Fact Verification & Preservation
After EVERY subagent turn:
1. Check the hidden `BROWSER_HOST_FACTS` message: verify `visited_origins`, `blocked_origins`,
   and extract the exact `latest_screenshot` path.
2. Visually inspect `latest_screenshot` using `read_file` to confirm the target UI state / HTTP
   status / JSON body is legible and unclipped.
3. Copy `latest_screenshot` to `<phase_dir>/screenshots/<tc_id>_<slug>.png` so the phase folder
   is self-contained and persistent.
4. Never cite a screenshot path that was not listed in `BROWSER_HOST_FACTS`.

### Console Error & Warning Monitoring (Non-Blocking)
On **every** browser subagent turn, instruct the subagent to capture console/network/UI hygiene
signals and return deduplicated findings alongside the TC result:
- **Console & page errors**: If `page.on('console')` / `page.on('pageerror')` are available, listen
  for `warning`/`error` and `pageerror`. In sandboxed webview browsers where those listeners are
  unsupported, inspect the browser HUD `ConsoleErrors:` output and `page.networkRequests()` for
  unexpected `>= 400` responses, **and** scan rendered DOM text for untranslated dotted i18n keys
  (e.g., `transaction.*`, `master.*`, `common.*`, `validation.*`) plus broken `<img>` tags
  (`src=""` or `naturalWidth === 0`).

- **Non-blocking rule**: Console warnings/errors do **not** turn a functionally passing TC into
  `FAIL` unless they directly break the TC's acceptance criteria. Keep executing the full checklist.
- **Filter for fixable findings only**:
  - **Include**: Missing i18n/translation key warnings or raw dotted keys in visible text,
    Vue/React runtime/prop/key/hydration warnings, uncaught JS exceptions (`TypeError`,
    `ReferenceError`, unhandled promise rejections), broken local assets/images, and unexpected
    4xx/5xx XHR/fetch errors during happy paths.
  - **Exclude (noise)**: Vite HMR chatter, third-party/extension noise, and **expected** `403`/`422`
    HTTP responses intentionally triggered by negative test cases.
- **Triage**: When a fixable console or DOM hygiene finding appears, locate the exact source file
  and line number read-only and log it in the report's **Console Warnings & Errors (Non-Blocking,
  Fixable)** section.

### What Runs in Browser vs. Jev Runner vs. Backend CLI
- **In `jev-e2e-runner` (Hybrid Fast Mode)**: All `mode: "jev"` web UI flows (Playwright + Jev)
  AND all `mode: "jev"` API test cases (direct HTTP + Swagger-style visual API evidence cards).
- **ALWAYS in `browser` subagent (Full `/browser` Mode, plus `browser_only` / `UNCERTAIN` Hybrid
  escalations)**: All assigned WEB UI flows (login, form fills, saves, reloads, modals, PDF views,
  tab switches) AND any Swagger UI schema inspections. Never use `curl`/scripts to bypass assigned
  `/browser` TCs.
- **Permitted via CLI (`docker exec ... php artisan tinker` / SQL)**:
  - DB column assertions explicitly requested by the checklist (e.g., `bankers_clause_region = null`,
    exact enum values, child rows untouched, timestamp/actor columns).
  - Forced `403` / `422` assertions on **hidden** WEB action endpoints where the UI button is
    absent and `webview_browser` sandbox forbids arbitrary `page.evaluate`/`fetch` (invoke through
    the real app kernel with session + CSRF token acting as the target user).
  - Creating and later **deleting** minimal synthetic negative-guard fixtures (e.g., attaching a
    temporary GL header / receipt / voucher / letter row when the local DB has zero existing rows
    for a negative-guard TC). Always clean up synthetic rows at the end of the run.

---

## 5. Handling Blockers & Real Defects

### Environment Blockers
- **Stopped dependent container** (e.g., PDF doc-service port 8020 returning connection refused):
  inspect `docker ps -a`; if an existing local dependency container is simply exited, start it
  and retry the browser step.
- **Mid-run branch switch / external file edits**: stop immediately without touching git, report
  progress completed so far, and ask the user to restore the target branch before resuming.

### Real Application Defects & Spec Mismatches
When a test case fails an assertion:
1. Still capture and save the failing screenshot (`screenshots/<tc_id>_<slug>_FAIL.png`).
2. Do **NOT** edit application code mid-QA run.
3. Inspect the relevant source file **read-only** to pinpoint the exact file path and line number
   causing the failure (e.g., Vue comparing `status === 5` against enum value `6`, or an action
   omitting specific DB columns).
4. Record the TC as **FAIL** (broken behavior) or **PARTIAL** (core behavior passes, secondary
   spec/DB expectation differs), note any minor non-blocking UI defects (such as raw i18n keys)
   separately, and **continue executing all remaining suites** so one bug never hides others.
