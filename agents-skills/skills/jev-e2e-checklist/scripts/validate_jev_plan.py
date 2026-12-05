#!/usr/bin/env python3
"""Zero-dependency validator for e2e-jev.json v1 test plans.

Usage:
    python3 validate_jev_plan.py <path/to/e2e-jev.json>
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Set

VALID_MODES = {"jev", "browser_only"}
VALID_KINDS = {"web", "api"}
VALID_ACTIONS = {
    "goto",
    "click",
    "fill",
    "type",
    "select",
    "combobox",
    "check",
    "uncheck",
    "upload",
    "press",
    "hover",
    "scroll_to",
    "reload",
    "wait",
    "wait_for_selector",
    "wait_for_text",
    "wait_for_network_idle",
    "capture_url_regex",
    "capture_text",
    "clear_network_log",
}
VALID_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
VALID_DET_TYPES = {
    "status",
    "json_path",
    "body_contains",
    "body_not_contains",
    "header_contains",
    "url_contains",
    "url_not_contains",
    "text_visible",
    "text_hidden",
    "selector_visible",
    "selector_hidden",
    "selector_disabled",
    "selector_enabled",
    "input_value",
    "no_network_match",
    "network_match",
}
VALID_JEV_TYPES = {"noul", "choice", "score"}


def expand_real_home(raw: str) -> Path:
    if raw == "~" or raw.startswith("~/"):
        home = os.environ.get("HOME", str(Path.home()))
        if "/.antigravity-profiles/" in home:
            home = home.split("/.antigravity-profiles/")[0]
        return Path(home) / raw[2:] if raw.startswith("~/") else Path(home)
    return Path(os.path.expanduser(raw))


def validate_plan(data: Dict[str, Any]) -> tuple[List[str], List[str], Dict[str, int]]:
    errors: List[str] = []
    warnings: List[str] = []
    counts = {"suites": 0, "web_jev": 0, "api_jev": 0, "browser_only": 0, "jev_questions": 0}

    if not isinstance(data, dict):
        return ["Top-level JSON must be an object."], [], counts

    if str(data.get("schema_version", "")) != "1.0":
        errors.append(f"schema_version must be '1.0' (got {data.get('schema_version')!r}).")

    meta = data.get("meta")
    if not isinstance(meta, dict):
        errors.append("Missing or invalid 'meta' object.")
    else:
        for req in ("title", "base_url"):
            if not meta.get(req):
                errors.append(f"meta.{req} is required.")

    jev_cfg = data.get("jev", {})
    if jev_cfg and not isinstance(jev_cfg, dict):
        errors.append("'jev' must be an object.")
    elif isinstance(jev_cfg, dict):
        pt = jev_cfg.get("pass_threshold", 0.85)
        ft = jev_cfg.get("fail_threshold", 0.15)
        if not (0.0 <= ft < pt <= 1.0):
            errors.append(f"Invalid jev thresholds: fail_threshold={ft}, pass_threshold={pt}.")

    preflight = data.get("preflight", {})
    accounts: Set[str] = set()
    upload_names: Set[str] = set()
    if isinstance(preflight, dict):
        if isinstance(preflight.get("accounts"), dict):
            accounts = set(preflight["accounts"].keys())
        for uf in preflight.get("upload_files", []):
            if isinstance(uf, dict) and uf.get("name"):
                upload_names.add(str(uf["name"]))

    suites = data.get("suites")
    if not isinstance(suites, list) or not suites:
        errors.append("'suites' must be a non-empty list.")
        return errors, warnings, counts

    seen_tc_ids: Set[str] = set()
    seen_screenshots: Set[str] = set()

    for s_idx, suite in enumerate(suites):
        counts["suites"] += 1
        s_prefix = f"suites[{s_idx}]"
        if not isinstance(suite, dict):
            errors.append(f"{s_prefix} must be an object.")
            continue
        if not suite.get("id") or not suite.get("title"):
            errors.append(f"{s_prefix} requires 'id' and 'title'.")
        tcs = suite.get("test_cases")
        if not isinstance(tcs, list) or not tcs:
            errors.append(f"{s_prefix}.test_cases must be a non-empty list.")
            continue

        for t_idx, tc in enumerate(tcs):
            p = f"{s_prefix}.test_cases[{t_idx}]"
            if not isinstance(tc, dict):
                errors.append(f"{p} must be an object.")
                continue
            tc_id = tc.get("id")
            if not tc_id or not isinstance(tc_id, str):
                errors.append(f"{p}.id must be a non-empty string.")
            elif tc_id in seen_tc_ids:
                errors.append(f"Duplicate test case id: {tc_id}")
            else:
                seen_tc_ids.add(tc_id)
                p = f"{tc_id}"

            if not tc.get("title"):
                errors.append(f"{p}: missing 'title'.")

            mode = tc.get("mode")
            kind = tc.get("kind")
            if mode not in VALID_MODES:
                errors.append(f"{p}: invalid mode {mode!r} (expected one of {sorted(VALID_MODES)}).")
            if kind not in VALID_KINDS:
                errors.append(f"{p}: invalid kind {kind!r} (expected one of {sorted(VALID_KINDS)}).")

            acct = tc.get("account")
            if acct is not None and accounts and acct not in accounts:
                errors.append(f"{p}: account {acct!r} not defined in preflight.accounts ({sorted(accounts)}).")

            if mode == "browser_only":
                counts["browser_only"] += 1
                if not tc.get("reason"):
                    warnings.append(f"{p}: browser_only TC should include a 'reason'.")
                continue

            if mode == "jev" and kind == "web":
                counts["web_jev"] += 1
                steps = tc.get("steps")
                if not isinstance(steps, list) or not steps:
                    errors.append(f"{p}: web Jev TC requires a non-empty 'steps' array.")
                else:
                    for st_idx, st in enumerate(steps):
                        if not isinstance(st, dict):
                            errors.append(f"{p}.steps[{st_idx}] must be an object.")
                            continue
                        act = st.get("action")
                        if act not in VALID_ACTIONS:
                            errors.append(f"{p}.steps[{st_idx}]: invalid action {act!r}.")
                        if act == "goto" and not st.get("url"):
                            errors.append(f"{p}.steps[{st_idx}]: goto requires 'url'.")
                        if act == "upload":
                            fname = st.get("file")
                            if not fname:
                                errors.append(f"{p}.steps[{st_idx}]: upload requires 'file'.")
                            elif upload_names and fname not in upload_names and not Path(fname).is_absolute():
                                warnings.append(f"{p}.steps[{st_idx}]: upload file {fname!r} not in preflight.upload_files.")
                        if act == "capture_url_regex" and (not st.get("var") or not st.get("pattern")):
                            errors.append(f"{p}.steps[{st_idx}]: capture_url_regex requires 'var' and 'pattern'.")

            elif mode == "jev" and kind == "api":
                counts["api_jev"] += 1
                req = tc.get("request")
                if not isinstance(req, dict):
                    errors.append(f"{p}: api Jev TC requires 'request' object.")
                else:
                    method = str(req.get("method", "")).upper()
                    if method not in VALID_HTTP_METHODS:
                        errors.append(f"{p}.request.method invalid: {method!r}.")
                    if not req.get("url"):
                        errors.append(f"{p}.request.url is required.")

            # Validate assertions
            assertions = tc.get("assertions", {})
            if assertions and not isinstance(assertions, dict):
                errors.append(f"{p}.assertions must be an object.")
            elif isinstance(assertions, dict):
                for a_idx, det in enumerate(assertions.get("deterministic", [])):
                    if not isinstance(det, dict) or det.get("type") not in VALID_DET_TYPES:
                        errors.append(f"{p}.assertions.deterministic[{a_idx}]: invalid assertion type.")
                jev_q = assertions.get("jev", {})
                if jev_q and not isinstance(jev_q, dict):
                    errors.append(f"{p}.assertions.jev must be an object mapping question_name -> spec.")
                elif isinstance(jev_q, dict):
                    for qname, qspec in jev_q.items():
                        counts["jev_questions"] += 1
                        if not isinstance(qspec, dict):
                            errors.append(f"{p}.assertions.jev.{qname} must be an object.")
                            continue
                        qtype = qspec.get("type")
                        if qtype not in VALID_JEV_TYPES:
                            errors.append(f"{p}.assertions.jev.{qname}: invalid type {qtype!r}.")
                        if not qspec.get("instructions"):
                            errors.append(f"{p}.assertions.jev.{qname}: missing 'instructions'.")
                        if qtype == "noul" and not isinstance(qspec.get("expect"), bool):
                            errors.append(f"{p}.assertions.jev.{qname}: noul requires boolean 'expect'.")
                        if qtype == "choice":
                            crit = qspec.get("criteria")
                            if not isinstance(crit, dict) or len(crit) < 2:
                                errors.append(f"{p}.assertions.jev.{qname}: choice requires 'criteria' dict (>=2 options).")
                            elif qspec.get("expect") not in crit:
                                errors.append(f"{p}.assertions.jev.{qname}: choice 'expect' must match a key in 'criteria'.")
                        if qtype == "score":
                            levels = qspec.get("levels") or qspec.get("criteria")
                            if not levels:
                                errors.append(f"{p}.assertions.jev.{qname}: score requires 'levels' or 'criteria'.")

            # Validate db_checks
            for d_idx, dbc in enumerate(tc.get("db_checks", [])):
                if not isinstance(dbc, dict) or not dbc.get("cmd"):
                    errors.append(f"{p}.db_checks[{d_idx}]: requires 'cmd'.")

            # Validate screenshot metadata
            shot = tc.get("screenshot")
            if isinstance(shot, dict) and shot.get("filename"):
                fn = str(shot["filename"])
                if not re.match(r"^[A-Za-z0-9._-]+\.(png|jpg|jpeg)$", fn):
                    errors.append(f"{p}.screenshot.filename must be a clean PNG/JPG basename (got {fn!r}).")
                elif fn in seen_screenshots:
                    warnings.append(f"{p}: duplicate screenshot filename {fn!r}.")
                else:
                    seen_screenshots.add(fn)
            elif mode == "jev":
                warnings.append(f"{p}: no screenshot.filename configured.")

    return errors, warnings, counts


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 validate_jev_plan.py <path/to/e2e-jev.json>", file=sys.stderr)
        return 2

    plan_path = expand_real_home(sys.argv[1]).resolve()
    if not plan_path.is_file():
        print(f"ERROR: file not found: {plan_path}", file=sys.stderr)
        return 1

    try:
        data = json.loads(plan_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"ERROR: invalid JSON in {plan_path}: {exc}", file=sys.stderr)
        return 1

    errors, warnings, counts = validate_plan(data)
    for w in warnings:
        print(f"WARN: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print(
        f"OK: valid e2e-jev.json ({plan_path}) — "
        f"{counts['suites']} suite(s), "
        f"{counts['web_jev']} web-jev, "
        f"{counts['api_jev']} api-jev, "
        f"{counts['browser_only']} browser-only, "
        f"{counts['jev_questions']} Jev assertion(s)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
