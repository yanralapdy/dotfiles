# E2E Runner — Gold-Standard Examples

Concrete reference examples modeled on a verified live browser QA run so checklists and reports
maintain consistent rigor even when executed by medium-thinking models.

---

## Example A — Medium-Model-Ready E2E Checklist (`e2e-checklist.md`)

```markdown
# E2E QA Checklist — DNCN Nullify, Cancel Hierarchy & Installments (Phase 1)

> **Project**: `prosper`  
> **Plan**: `dncn-nullify-cancel-locks-and-installments`  
> **Phase**: `phase-1-cancel-and-locks` (Tasks `T-01`, `T-02`)  
> **Branch**: `feat/dncn-nullify-cancel-locks-and-installments`  
> **WEB URL**: `http://localhost:8018`  
> **Swagger UI**: `http://localhost:8018/api/documentation`

## 0. Pre-Flight Setup

1. Clear Laravel caches:
   ```bash
   docker exec prosper_app_dev php artisan optimize:clear
   ```
2. Ensure local PDF doc-service containers (`doc-service`, `premiro-doc-services-nginx-1`, `premiro-doc-services-redis-1` on port `8020`) are running for non-draft Print.
3. Mint Sanctum Bearer token for Swagger UI:
   ```bash
   docker exec prosper_app_dev php artisan tinker --execute='echo App\Models\Master\User::where("email","admin@premiro.com")->first()->createToken("e2e-qa")->plainTextToken;'
   ```
4. Stage a tiny valid PDF (`qa_closing_file.pdf`) for Closing file upload.

### Test Accounts

| Role Needed | Email | Password | Team / Scope |
|---|---|---|---|
| Owning Team Staff | `nindya@premiro.com` | `p@ssw0rd` | `bank (staff)` |
| Owning Team Manager | `mega.sutjiono@premiro.com` | `p@ssw0rd` | `bank (manager)` |
| Finance Manager | `zulfianti@premiro.com` | `p@ssw0rd` | `finance (manager)` |
| Global CEO | `aditya.budi@premiro.com` | `p@ssw0rd` | Global `ceo` |

## Suite 1 — Cancel DNCN Role Gate & Single Cancel (`T-01`)

### TC-1A-1 — Staff Cannot See or Invoke Cancel DN
- **Role / Auth**: Create/approve/print Main+OC Closing as `mega.sutjiono@premiro.com` + `zulfianti@premiro.com`, then log in as `nindya@premiro.com` / `p@ssw0rd`.
- **Start URL**: `http://localhost:8018/transaction/dncns/edit/<main_dncn_uuid>`
- **Steps**:
  1. [ ] Open the printed Main DNCN edit page as `nindya@premiro.com`.
  2. [ ] Verify **Cancel DN** button is hidden (`count: 0`).
  3. [ ] Verify direct `POST /transaction/dncns/<main_dncn_uuid>/cancel` acting as `nindya@premiro.com` returns `HTTP 403`.
- **Screenshot Checkpoint**: Scroll to approval/printed box + action bar + DN/CN No. footer; save as `screenshots/tc_1a_1_staff_hidden.png`.

### TC-1B-1 — API Cascade Cancel (`Main + OC + MA` Trio)
- **Endpoint**: `POST /api/transaction/dncns/{dncn_number}/cancel` in Swagger UI
- **Precondition**: Create Closing via `POST /api/transaction/closings` with `oc_amount: 50000`, `is_oc: true`, and `subbrokerages: [{"subbrokerage_code": "1CEKAJA", "position": "SUBMA", "amount": 10000, "percentage": 20}]` with `create_closing_dncn_detail: true`, `create_closing_insurer_detail: true`, `create_closing_subbrokerage_detail: true`.
- **Expected**:
  - [ ] `HTTP 200 OK` with `data` (primary cancel) and `cascaded_dncns` (2 items: OC + MA).
  - [ ] All 3 have `approval_status = 3` (`Director Approved`), `is_printed = true`, primary `main_dncn_id = null`, children `main_dncn_id = primary.id`.
- **Screenshot Checkpoint**: Swagger Server Response showing Request URL, `200`, and response JSON; save as `screenshots/tc_1b_1_api_cascade_cancel.png`.
```

---

## Example B — Gold-Standard E2E QA Report (`e2e-qa-report.md`)

```markdown
# E2E QA Execution Report — DNCN Nullify, Cancel Hierarchy & Installments (Phase 1)

- **Checklist Source**: [e2e-checklist.md](e2e-checklist.md)
- **Project / Plan / Phase**: `prosper` / `dncn-nullify-cancel-locks-and-installments` / `phase-1-cancel-and-locks`
- **Branch Tested**: `feat/dncn-nullify-cancel-locks-and-installments`
- **Target Origin**: `http://localhost:8018` (WEB UI & Swagger UI `/api/documentation`)
- **Execution Date**: `2026-12-03`
- **Pre-Flight Notes**: Cleared Laravel caches (`optimize:clear`), started local PDF doc-service containers (port `8020`), and authorized Swagger UI with Sanctum Bearer token.

---

## Executive Summary

| Suite | Scope | Overall Result | Key Findings |
|---|---|---|---|
| **Suite 1** | Cancel Role Gate & Single Cancel (`T-01`) | **FAIL (1 UI Bug)** (2/3) | Staff `403`, CEO/Manager visibility, and WEB single cancel passed. **FAIL in TC-1A-3**: Cancel DN & Nullify DN remain visible on Cancellation DNCN (`status = 6`) due to `status === 5` bug in Vue. |
| **Suite 2** | Nullify DNCN & Guards (`T-06`) | **PARTIAL (1 DB Gap)** (4/5) | WEB/API Nullify and all `422` guards passed; `manager_id`/`finance_id`/`director_id` stay populated in DB. |

> [!CAUTION]
> **Defect 1 (Confirmed Frontend Bug — TC-1A-3):**
> On Cancellation DNCN `88000060` (`DncnStatusEnum::STATUS_CANCEL = 6`), **Cancel DN** and **Nullify DN** buttons remain visible because `FormClosing/Index.vue:481` checks `Number(props.data?.status) === 5` instead of `6`. Backend `/cancel` and `/nullify` correctly return `HTTP 422`.

> [!WARNING]
> **Defect 2 (DB Spec Mismatch — TC-2A-1):**
> `NullifyDncnAction.php:144-157` clears timestamps and `printer_id` but leaves `manager_id`, `finance_id`, and `director_id` populated.

---

## Console Warnings & Errors (Non-Blocking, Fixable)

| Severity | TC(s) / Route | Console Message | Suggested Fix / Likely Source |
|---|---|---|---|
| `Warning` | `TC-3-1` (`/transaction/closings/edit/...`) | `[intlify] Not found 'transaction.Rows are fully editable until their DN/CN is generated.' key in 'en' locale.` | Add key to `resources/js/i18n/transaction/en.ts` (and `id.ts`) |

---

## Suite 1 — Cancel DNCN Role Gate & Single Cancel (`T-01`)

### TC-1A-1 — Staff Cannot See or Invoke Cancel DN — **PASS**
- **Account**: `nindya@premiro.com` (`bank` Staff)
- **URL**: `http://localhost:8018/transaction/dncns/edit/a454d496-852c-4b1e-abcb-e70c8db804e5` (`88000058`)
- **Verified**:
  - **Cancel DN** (`count: 0`) and **Nullify DN** (`count: 0`) hidden in UI.
  - Direct Laravel POST `/cancel` and `/nullify` as `nindya@premiro.com` both returned **`HTTP 403`**.

![TC-1A-1 Staff Role Gate Hidden](screenshots/tc_1a_1_staff_hidden.png)

### TC-1A-3 — Cancellation DNCN Workflow (`88000060`) — **FAIL (Frontend UI Bug)**
- **Account**: `zulfianti@premiro.com` (Finance Approve) → `mega.sutjiono@premiro.com` (Print)
- **Workflow Result**: Finance Approve & Print succeeded (`HTTP 200`); backend `/cancel` & `/nullify` return `HTTP 422`.
- **UI Failure**: **Cancel DN** (`count: 1`) and **Nullify DN** (`count: 1`) stayed visible after reload due to `FormClosing/Index.vue:481` (`status === 5` vs enum `6`).

![TC-1A-3 FAIL Cancel DN and Nullify DN Still Visible](screenshots/tc_1a_3_cancel_dncn_workflow_FAIL.png)
```
