# `e2e-jev.json` v1 Specification

Canonical contract produced by `jev-e2e-checklist` and executed by `jev-e2e-runner`.

---

## 1. Top-Level Structure

```json
{
  "schema_version": "1.0",
  "meta": {
    "title": "Human-readable phase title",
    "project": "project-slug",
    "plan": "plan-slug",
    "phase": "phase-slug",
    "branch": "feat/branch-name",
    "checklist_file": "e2e-checklist.md",
    "base_url": "http://localhost:8018",
    "swagger_url": "http://localhost:8018/api/documentation",
    "default_viewport": { "width": 1440, "height": 900 }
  },
  "jev": {
    "model_typesafe": "jev-latest",
    "model_openrouter": "typesafe/jev-1.14",
    "pass_threshold": 0.85,
    "fail_threshold": 0.15,
    "timeout_seconds": 15,
    "max_state_chars": 12000
  },
  "preflight": {
    "branch_check": "feat/branch-name",
    "commands": [
      { "label": "Clear caches", "cmd": "docker exec app php artisan optimize:clear" }
    ],
    "token_command": {
      "var": "API_TOKEN",
      "cmd": "..."
    },
    "upload_files": [
      { "name": "qa_sample.pdf", "type": "minimal_pdf" }
    ],
    "accounts": {
      "manager": { "email": "manager@example.com", "password": "...", "role": "bank (manager)" }
    },
    "login_flow": {
      "url": "/login",
      "email_selector": "input[type='email'], input[name='email']",
      "password_selector": "input[type='password'], input[name='password']",
      "submit_selector": "button[type='submit']",
      "wait_url_not": "/login",
      "post_login_wait_ms": 800
    }
  },
  "suites": [ ... ]
}
```

### Built-In Runtime Variables (`{{VAR}}`)
Interpolated across URLs, step values, headers, payloads, DB commands, and assertions:
- `{{TODAY}}` (`YYYY-MM-DD`), `{{TODAY_PLUS_14}}`, `{{TODAY_PLUS_365}}`, `{{TIMESTAMP}}`
- Any variable produced by `preflight.token_command` (e.g., `{{API_TOKEN}}`)
- Any variable captured by an earlier TC's `capture` block (e.g., `{{CREATED_ID}}`)

---

## 2. Classification Matrix (`jev` vs `browser_only`)

| Scenario | `mode` | `kind` | Why |
|---|---|---|---|
| Login, form fill, submit, reload, disabled/hidden button checks | `jev` | `web` | Playwright drives actions deterministically; Jev checks UI state in ~200ms |
| Network silence (`no_network_match`), console/i18n hygiene | `jev` | `web` | Playwright intercepts every request/console event natively |
| REST / Swagger endpoint tests (`200`/`201`/`403`/`422`, JSON checks) | `jev` | `api` | Direct HTTP (~50ms) + Swagger-style API evidence card in report |
| DB column / enum / side-effect checks | `jev` | `web` or `api` | Attached via `db_checks` shell commands |
| Multi-page generated PDF visual check, canvas/drag-and-drop, SSO/2FA/CAPTCHA | `browser_only` | `web` | Requires live visual/interactive `/browser` session |
| Explicit Swagger UI schema visual inspection (OpenAPI rendering check) | `browser_only` | `web` | Only when verifying Swagger UI itself (not endpoint behavior) |

---

## 3. Suite & Test Case Schema

```json
{
  "id": "suite-1",
  "title": "Suite 1 — Capability Name (T-01)",
  "test_cases": [ ... ]
}
```

### Common Test Case Fields
| Field | Required | Values / Notes |
|---|---|---|
| `id` | Yes | Unique TC ID, e.g., `TC-1A-1` |
| `title` | Yes | Concise scenario title |
| `mode` | Yes | `"jev"` or `"browser_only"` |
| `kind` | Yes | `"web"` or `"api"` |
| `description` | Recommended | Shown in QA report & Swagger-style API evidence card |
| `account` | For `web` | Key from `preflight.accounts` (or `null` for unauthenticated) |
| `reason` | For `browser_only` | Why this TC must run in `/browser` |
| `depends_on` | Optional | Array of TC IDs; runner skips if a prerequisite failed |
| `allow_http_errors` | Optional | Array of expected negative HTTP statuses (e.g., `[403, 422]`) so console/network monitor ignores intentional errors |

---

## 4. Web Step Actions (`kind: "web"`)

Every interactive action accepts:
- `selector` *(optional)* — CSS/Playwright locator tried first (0ms AI).
- `target` *(recommended)* — Human-readable label/button text used by Playwright smart locators (`get_by_label`, `get_by_role`, `get_by_placeholder`, `get_by_text`) and by Jev `choice` fallback.
- `jev_fallback` *(optional, default `true`)* — When `selector` and smart locators miss, send numbered visible interactive elements to Jev `choice` to pick the right target.

| `action` | Parameters | Behavior |
|---|---|---|
| `goto` | `url` (relative or absolute), `wait_until` (`domcontentloaded`\|`networkidle`) | Navigate and wait for load |
| `click` | `target`, `selector`, `force`, `jev_fallback` | Click element |
| `fill` | `target`, `selector`, `value`, `clear` (default `true`), `jev_fallback` | Fill text input/textarea |
| `type` | `target`, `selector`, `value`, `delay_ms` | Type character-by-character (for live search/masks) |
| `select` | `target`, `selector`, `value` or `label`, `jev_fallback` | Native `<select>` option selection |
| `combobox` | `target`, `selector`, `value`, `option_text`, `press_enter` | Click searchable dropdown (Vue-Select / PrimeVue / AntD), type search, pick option |
| `check` / `uncheck` | `target`, `selector`, `jev_fallback` | Toggle checkbox/radio |
| `upload` | `target`, `selector`, `file` (filename from `preflight.upload_files` or path) | Attach file to `<input type="file">` |
| `press` | `key` (e.g. `Enter`, `Escape`), optional `selector`/`target` | Press keyboard key |
| `hover` | `target`, `selector` | Hover element |
| `scroll_to` | `target`, `selector`, or `y` | Scroll element or offset into view |
| `reload` | `wait_until` | Reload current page |
| `wait` | `ms` | Short explicit sleep (keep minimal; prefer `wait_for_selector` / `wait_for_text`) |
| `wait_for_selector` | `selector`, `state` (`visible`\|`hidden`\|`attached`), `timeout_ms` | Wait for element state |
| `wait_for_text` | `text`, `timeout_ms` | Wait until text appears on page |
| `wait_for_network_idle` | `timeout_ms` | Wait for XHR/fetch idle |
| `capture_url_regex` | `var`, `pattern`, `group` (default `1`) | Extract ID/UUID from current URL into `{{var}}` |
| `capture_text` | `var`, `selector`, `regex` (optional) | Extract visible element text into `{{var}}` |
| `clear_network_log` | *(none)* | Reset recorded network requests before an action whose network silence you want to verify |

---

## 5. API Request Spec (`kind: "api"`)

```json
"request": {
  "method": "POST",
  "url": "/api/transaction/closings",
  "query": { "page": "1" },
  "headers": {
    "Authorization": "Bearer {{API_TOKEN}}",
    "Accept": "application/json",
    "Content-Type": "application/json"
  },
  "payload": { "number_of_storey": "UP_TO_9" },
  "timeout_seconds": 20
},
"capture": {
  "CLOSING_ID": "data.id",
  "CLOSING_UUID": "data.uuid"
}
```

- `capture` maps variable name → dot-path inside parsed JSON response (supports array indexes like `data.items.0.id`).
- Non-2xx responses (`400`, `403`, `422`, `500`) are captured cleanly (status, headers, parsed JSON or raw text) for assertions and evidence card rendering.

---

## 6. Assertions (`deterministic` + `jev`) & `db_checks`

### Deterministic Assertions (`assertions.deterministic[]`)
Run at 0ms AI cost with 100% precision:

| `type` | Applies To | Fields |
|---|---|---|
| `status` | `api` | `equals` (int) or `in` (int[]) |
| `json_path` | `api` | `path` (dot-path), plus one of: `equals`, `not_equals`, `contains`, `exists` (bool), `is_null` (bool), `type` (`string`\|`number`\|`bool`\|`list`\|`dict`) |
| `body_contains` / `body_not_contains` | `api` | `value` (substring, case-insensitive optional `ignore_case: true`) |
| `header_contains` | `api` | `header`, `value` |
| `url_contains` / `url_not_contains` | `web` | `value` |
| `text_visible` / `text_hidden` | `web` | `value` |
| `selector_visible` / `selector_hidden` | `web` | `selector` |
| `selector_disabled` / `selector_enabled` | `web` | `selector` |
| `input_value` | `web` | `selector`, `equals` (or `contains`) |
| `no_network_match` / `network_match` | `web` | `pattern` (substring or regex), optional `method`, optional `status` |

### Jev Semantic Assertions (`assertions.jev{}`)
Evaluated in **one parallel Jev API call** against compact page state (`URL` + `Title` + `ARIA snapshot` + `visible form values`) for `web` TCs, or response JSON for `api` TCs:

```json
"jev": {
  "region_is_plain_text_input": {
    "type": "noul",
    "instructions": "Is the Region field rendered as a plain text input (textbox) rather than a dropdown/combobox?",
    "expect": true
  },
  "has_untranslated_i18n_keys": {
    "type": "noul",
    "instructions": "Is any raw dotted translation key like 'transaction.foo' visible in the rendered page?",
    "expect": false
  },
  "status_badge_state": {
    "type": "choice",
    "instructions": "What payment status is currently displayed for the DNCN?",
    "criteria": {
      "pending_insured": "Shows 'Pending Insured'",
      "paid": "Shows 'Paid'",
      "other": "Shows another status or is missing"
    },
    "expect": "pending_insured"
  }
}
```

Confidence gating (using `jev.pass_threshold` = `0.85`, `jev.fail_threshold` = `0.15`):
- `noul` with `expect: true`: `>= 0.85` → `PASS`, `<= 0.15` → `FAIL`, `(0.15, 0.85)` → `UNCERTAIN` (escalate).
- `noul` with `expect: false`: `<= 0.15` → `PASS`, `>= 0.85` → `FAIL`, `(0.15, 0.85)` → `UNCERTAIN`.
- `choice`: `choice == expect` and top probability `>= 0.85` → `PASS`; `choice != expect` and `prob(expect) <= 0.15` → `FAIL`; otherwise `UNCERTAIN`.
- `score`: `score == expect` (or in `expect_in`) and `prob >= 0.85` → `PASS`; otherwise `FAIL`/`UNCERTAIN`.

### DB / Backend Checks (`db_checks[]`)
```json
"db_checks": [
  {
    "label": "Confirm Region & Branch cleared to NULL",
    "cmd": "docker exec prosper_app_dev php artisan tinker --execute=\"echo json_encode(App\\Models\\Closing::find({{CLOSING_ID}})->only(['bankers_clause_region','bankers_clause_branch']));\"",
    "expect_contains": ["\"bankers_clause_region\":null", "\"bankers_clause_branch\":null"],
    "expect_not_contains": ["Kanwil"],
    "expect_exit_code": 0
  }
]
```

---

## 7. Screenshot & API Evidence Card Config

```json
"screenshot": {
  "filename": "tc_1a_1_closing_reload.png",
  "caption": "TC-1A-1 — Closing Edit Page After Reload",
  "scroll_to": null,
  "full_page": false,
  "render_api_card": true
}
```
- For `kind: "web"`, saves Playwright PNG screenshot to `<phase_dir>/screenshots/<filename>`.
- For `kind: "api"`, `render_api_card: true` (default) renders a Swagger-style visual evidence card PNG (`screenshots/<filename>`) displaying API description, method/endpoint, formatted request payload, HTTP status + latency, formatted response JSON, and assertion results.
