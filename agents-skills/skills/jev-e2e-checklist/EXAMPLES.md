# Concrete `e2e-jev.json` Example

Shows all three patterns in one file:
1. `TC-1A-1` — `mode: "jev"`, `kind: "web"` (Playwright form fill + network silence + parallel Jev `noul` assertions + DB check + PNG screenshot)
2. `TC-1B-1` / `TC-1B-2` — `mode: "jev"`, `kind: "api"` (Direct HTTP `201` + `422` negative test + `capture` variable chaining + Swagger-style API evidence card)
3. `TC-5-1` — `mode: "browser_only"` (Reserved for live `/browser` visual PDF inspection)

```json
{
  "schema_version": "1.0",
  "meta": {
    "title": "DNCN Nullify, StoreyEnum & Free-Text Region/Branch",
    "project": "prosper",
    "plan": "dncn-nullify-cancel-locks-and-installments",
    "phase": "all-suites",
    "branch": "feat/dncn-nullify-cancel-locks-and-installments",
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
    "branch_check": "feat/dncn-nullify-cancel-locks-and-installments",
    "commands": [
      {
        "label": "Clear Laravel caches",
        "cmd": "docker exec prosper_app_dev php artisan optimize:clear"
      }
    ],
    "token_command": {
      "var": "API_TOKEN",
      "cmd": "docker exec prosper_app_dev php artisan tinker --execute=\"echo App\\Models\\User::where('email','mega.sutjiono@premiro.com')->first()->createToken('jev-e2e')->plainTextToken;\""
    },
    "upload_files": [
      { "name": "qa_closing_file.pdf", "type": "minimal_pdf" }
    ],
    "accounts": {
      "bank_manager": {
        "email": "mega.sutjiono@premiro.com",
        "password": "password",
        "role": "bank (manager)"
      }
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
  "suites": [
    {
      "id": "suite-1",
      "title": "Suite 1 — number_of_storey & Free-Text Region/Branch (T-07, T-08)",
      "test_cases": [
        {
          "id": "TC-1A-1",
          "title": "WEB Closing Form — StoreyEnum + free-text Region/Branch save & reload",
          "mode": "jev",
          "kind": "web",
          "account": "bank_manager",
          "description": "Verify Region & Branch render as plain text inputs with zero legacy dropdown API calls and persist trimmed values after reload.",
          "steps": [
            { "action": "goto", "url": "/transaction/closings/create", "wait_until": "networkidle" },
            { "action": "clear_network_log" },
            { "action": "select", "target": "Number of Storey", "value": "UP_TO_9", "jev_fallback": true },
            { "action": "combobox", "target": "Banker Clause", "value": "1CIMB", "jev_fallback": true },
            { "action": "fill", "target": "Region", "value": "  Kanwil Khusus QA Test  ", "jev_fallback": true },
            { "action": "fill", "target": "Branch", "value": "  Cabang Merdeka QA  ", "jev_fallback": true },
            { "action": "upload", "target": "Closing File", "file": "qa_closing_file.pdf" },
            { "action": "click", "target": "Save", "jev_fallback": true },
            { "action": "wait_for_network_idle" },
            { "action": "reload", "wait_until": "networkidle" }
          ],
          "assertions": {
            "deterministic": [
              { "type": "no_network_match", "pattern": "banker-clause-regions" },
              { "type": "no_network_match", "pattern": "banker-clause-branches" }
            ],
            "jev": {
              "region_and_branch_are_free_text": {
                "type": "noul",
                "instructions": "Are both Region and Branch rendered as plain text inputs (textbox) rather than dropdown selects?",
                "expect": true
              },
              "trimmed_values_persisted": {
                "type": "noul",
                "instructions": "Does Number of Storey show UP_TO_9, Region show 'Kanwil Khusus QA Test', and Branch show 'Cabang Merdeka QA' with no leading/trailing spaces?",
                "expect": true
              },
              "has_raw_i18n_keys": {
                "type": "noul",
                "instructions": "Does the rendered page show any untranslated dotted translation key like 'transaction.something'?",
                "expect": false
              }
            }
          },
          "db_checks": [],
          "screenshot": {
            "filename": "tc_1a_1_closing_freetext_reload.png",
            "caption": "TC-1A-1 — Closing Edit Page After Reload (StoreyEnum + Trimmed Region/Branch)"
          }
        },
        {
          "id": "TC-1B-1",
          "title": "API Closing Store — valid free-text payload (201 Created)",
          "mode": "jev",
          "kind": "api",
          "account": "bank_manager",
          "description": "POST /api/transaction/closings trims Region/Branch free-text and persists UP_TO_9 on both Closing and generated DNCN.",
          "request": {
            "method": "POST",
            "url": "/api/transaction/closings",
            "headers": {
              "Authorization": "Bearer {{API_TOKEN}}",
              "Accept": "application/json",
              "Content-Type": "application/json"
            },
            "payload": {
              "insured_code": "IBK-EMPL",
              "account_executive_code": "MIT00",
              "insurance_type_code": "EN07",
              "currency_code": "IDR",
              "status": "nb",
              "user_email": "mega.sutjiono@premiro.com",
              "transaction_date": "{{TODAY}}",
              "period_from": "{{TODAY}}",
              "period_to": "{{TODAY_PLUS_365}}",
              "due_date": "{{TODAY_PLUS_14}}",
              "sum_insured": 10000000,
              "premium_percentage": 10,
              "premium_amount": 1000000,
              "discount_percentage": 0,
              "discount_amount": 0,
              "brokerage_percentage": 25,
              "brokerage_amount": 250000,
              "policy_cost": 0,
              "stamp_duty": 0,
              "other_cost": 0,
              "exchange_rate": 1,
              "credit_term": 14,
              "is_prorate": false,
              "is_mop": false,
              "is_eq": false,
              "is_outstanding": false,
              "number_of_storey": "UP_TO_9",
              "bankers_clause": "1CIMB",
              "bankers_clause_region": "  API Free Text Region  ",
              "bankers_clause_branch": "  API Free Text Branch  ",
              "create_closing_dncn_detail": true,
              "create_closing_insurer_detail": true,
              "insurers": [
                {
                  "insurer_code": "SNM",
                  "is_leader": true,
                  "share_gift": 100,
                  "premium_amount": 1000000,
                  "brokerage_percentage": 25,
                  "brokerage_amount": 250000,
                  "net_amount": 750000,
                  "oc_percentage": 0,
                  "oc_amount": 0,
                  "is_oc": false
                }
              ]
            }
          },
          "capture": {
            "API_CLOSING_ID": "data.id"
          },
          "assertions": {
            "deterministic": [
              { "type": "status", "equals": 201 },
              { "type": "json_path", "path": "data.number_of_storey", "equals": "UP_TO_9" },
              { "type": "json_path", "path": "data.bankers_clause_region", "equals": "API Free Text Region" },
              { "type": "json_path", "path": "data.bankers_clause_branch", "equals": "API Free Text Branch" }
            ],
            "jev": {}
          },
          "db_checks": [],
          "screenshot": {
            "filename": "tc_1b_1_api_closing_store_201.png",
            "caption": "TC-1B-1 — API Exchange: POST /api/transaction/closings (201 Created)",
            "render_api_card": true
          }
        },
        {
          "id": "TC-1B-2",
          "title": "API Closing Store — invalid StoreyEnum rejected (422)",
          "mode": "jev",
          "kind": "api",
          "account": "bank_manager",
          "allow_http_errors": [422],
          "description": "Invalid number_of_storey ('5') must be rejected with HTTP 422 Unprocessable Entity.",
          "request": {
            "method": "POST",
            "url": "/api/transaction/closings",
            "headers": {
              "Authorization": "Bearer {{API_TOKEN}}",
              "Accept": "application/json",
              "Content-Type": "application/json"
            },
            "payload": {
              "number_of_storey": "5",
              "bankers_clause_region": 123
            }
          },
          "assertions": {
            "deterministic": [
              { "type": "status", "equals": 422 },
              { "type": "body_contains", "value": "number_of_storey" }
            ],
            "jev": {}
          },
          "screenshot": {
            "filename": "tc_1b_2_api_invalid_storey_422.png",
            "caption": "TC-1B-2 — API Exchange: POST /api/transaction/closings Invalid Enum (422)",
            "render_api_card": true
          }
        },
        {
          "id": "TC-5-1",
          "title": "Printed DNCN PDF visual layout verification",
          "mode": "browser_only",
          "kind": "web",
          "account": "bank_manager",
          "reason": "Requires visual inspection of rendered PDF viewer layout in /browser."
        }
      ]
    }
  ]
}
```
