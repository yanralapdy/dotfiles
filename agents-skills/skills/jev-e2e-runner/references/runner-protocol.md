# Jev E2E Runner Protocol

Operational details for `scripts/run_jev_e2e.py`.

---

## 1. Jev Provider Precedence & Fallback

`run_jev_e2e.py` resolves credentials from the current environment first, and if missing, safely
parses `JEV_API_KEY`, `TYPESAFE_API_KEY`, and `OPENROUTER_API_KEY` lines from `$REAL_HOME/.secrets`.

Default (`--provider auto`):
1. **Primary — TypeSafe Direct**: uses `JEV_API_KEY` (or `TYPESAFE_API_KEY`) against
   `POST https://api.typesafe.ai/v1/systemone` with `model: jev.model_typesafe` (`jev-latest`).
2. **Automatic Fallback — OpenRouter**: if no TypeSafe key is set, OR if TypeSafe returns HTTP
   `401` / `402` / `403` / `429` (e.g., exhausted balance), automatically retries via
   `OPENROUTER_API_KEY` against `POST https://openrouter.ai/api/v1/systemone` (falling back to
   `https://openrouter.ai/api/alpha/decisions` on 404) with `model: jev.model_openrouter`
   (`typesafe/jev-1.14`).

Force a specific provider with `--provider typesafe` or `--provider openrouter`, or skip Jev calls
altogether with `--no-jev` (deterministic assertions only).

---

## 2. Confidence Gating

Every Jev assertion produces a calibrated probability and is gated cleanly:

| Question Type | `PASS` | `FAIL` | `UNCERTAIN` (Escalate) |
|---|---|---|---|
| `noul` (`expect: true`) | `p >= pass_threshold` (`0.85`) | `p <= fail_threshold` (`0.15`) | `0.15 < p < 0.85` |
| `noul` (`expect: false`) | `p <= fail_threshold` (`0.15`) | `p >= pass_threshold` (`0.85`) | `0.15 < p < 0.85` |
| `choice` (`expect: key`) | `choice == expect` and `prob >= 0.85` | `choice != expect` and `prob(expect) <= 0.15` | Otherwise |
| `score` (`expect: level`) | `score == expect` and `prob >= 0.85` | `score != expect` and `prob(expect) <= 0.15` | Otherwise |

Test case status rollup:
- Any deterministic assertion, step error, or `db_check` fails → **`FAIL`**
- Any Jev assertion fails → **`FAIL`**
- Zero fails, at least one Jev assertion is `UNCERTAIN` → **`UNCERTAIN`**
- Everything passes → **`PASS`**

---

## 3. API Evidence Format (Replacing Swagger UI Screenshots)

Every `kind: "api"` test case runs via direct HTTP inside `run_jev_e2e.py` (typically 20–150ms)
and replaces slow Swagger UI browsing with formatted API evidence controlled by `--api-evidence`:

- **`card` (default)**: Renders a high-DPI, Swagger-styled PNG card (`screenshots/<tc>_<slug>.png`)
  containing Method pill, Endpoint URL, API Description, Request Headers/Payload JSON, Server
  Response HTTP Status + Latency + Response Body JSON, and Assertion results — embedded cleanly in
  `e2e-qa-report.md` and `e2e-qa-report.docx` alongside concise metadata bullets.
- **`markdown`**: Omits PNG card and embeds a structured Swagger-style Markdown block (API
  Description table + fenced `json` Request Payload + fenced `json` Response Result).
- **`both`**: Includes both the rendered Swagger-style PNG card and the copy-pasteable Markdown
  JSON blocks.

---

## 4. Profile Boundary & Playwright Cache

Inside Antigravity secondary profiles (`~/.antigravity-profiles/<name>`), `run_jev_e2e.py`:
- Resolves `REAL_HOME="${HOME%/.antigravity-profiles/*}"`.
- Automatically sets `PLAYWRIGHT_BROWSERS_PATH="$REAL_HOME/Library/Caches/ms-playwright"` when
  unset so Playwright finds the host's installed Chromium binary.
- Automatically re-execs with the Homebrew Playwright Python interpreter if invoked with a Python
  that lacks the `playwright` module.

---

## 5. CLI Reference

```bash
python3 "$REAL_HOME/.dotfiles/agents-skills/skills/jev-e2e-runner/scripts/run_jev_e2e.py" \
  "<phase_dir>/e2e-jev.json" \
  [--headed] \
  [--tc TC-1A-1,TC-1B-1] \
  [--suite suite-1] \
  [--provider auto|typesafe|openrouter] \
  [--api-evidence card|markdown|both] \
  [--skip-preflight] \
  [--no-jev] \
  [--no-docx] \
  [--dry-run]
```
