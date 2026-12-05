#!/usr/bin/env python3
"""Jev E2E Runner — Fast Playwright + Direct HTTP + TypeSafe Jev System One test executor.

Executes `mode: "jev"` test cases from `e2e-jev.json`:
- Drives Chromium via Playwright with per-role cached sessions (`storage_state`)
- Uses deterministic selectors first, with Jev `choice` fallback when markup drifts
- Runs parallel Jev `noul`/`choice`/`score` UI assertions (~150-300ms per TC)
- Executes API test cases directly via HTTP and renders Swagger-style evidence cards
- Captures console/network/broken-image/i18n hygiene signals automatically
- Runs DB shell checks (`db_checks`) and chains captured runtime variables (`{{VAR}}`)
- Supports JEV_API_KEY / TYPESAFE_API_KEY direct with automatic OPENROUTER_API_KEY fallback
- Writes `jev-results.json`, `screenshots/*.png`, `e2e-qa-report.md`, and `e2e-qa-report.docx`
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Bootstrap: resolve REAL_HOME, Playwright browser cache, and Python interpreter
# ---------------------------------------------------------------------------

def get_real_home() -> Path:
    home = os.environ.get("HOME", str(Path.home()))
    if "/.antigravity-profiles/" in home:
        home = home.split("/.antigravity-profiles/")[0]
    return Path(home)


def expand_real_home(raw: str) -> Path:
    if raw == "~" or raw.startswith("~/"):
        rh = get_real_home()
        return rh / raw[2:] if raw.startswith("~/") else rh
    return Path(os.path.expanduser(raw))


def maybe_reexec_with_playwright_python() -> None:
    """If current Python lacks `playwright`, re-exec using the Python behind `playwright` CLI."""
    if os.environ.get("_JEV_E2E_REEXEC") == "1":
        return
    try:
        import playwright  # noqa: F401
        return
    except ImportError:
        pass

    candidates: List[str] = []
    pw_bin = shutil.which("playwright")
    if pw_bin:
        try:
            first_line = Path(pw_bin).read_text(encoding="utf-8", errors="ignore").splitlines()[0]
            if first_line.startswith("#!"):
                interp = first_line[2:].strip().split()[0]
                if interp and Path(interp).is_file():
                    candidates.append(interp)
        except OSError:
            pass
    for fallback in (
        "/opt/homebrew/opt/python@3.14/bin/python3.14",
        "/opt/homebrew/opt/python@3.13/bin/python3.13",
        "/opt/homebrew/opt/python@3.12/bin/python3.12",
        "/opt/homebrew/bin/python3",
    ):
        if Path(fallback).is_file() and fallback not in candidates:
            candidates.append(fallback)

    for interp in candidates:
        if os.path.realpath(interp) == os.path.realpath(sys.executable):
            continue
        env = os.environ.copy()
        env["_JEV_E2E_REEXEC"] = "1"
        os.execve(interp, [interp, *sys.argv], env)


def configure_playwright_env() -> None:
    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        real_cache = get_real_home() / "Library" / "Caches" / "ms-playwright"
        if real_cache.is_dir():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(real_cache)
        else:
            linux_cache = get_real_home() / ".cache" / "ms-playwright"
            if linux_cache.is_dir():
                os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(linux_cache)


def launch_chromium_resilient(pw_cm: Any, *, headless: bool) -> Any:
    """Launch Playwright Chromium, falling back to newest cached ms-playwright revision or Chrome."""
    try:
        return pw_cm.chromium.launch(headless=headless)
    except Exception as first_err:
        if "Executable doesn't exist" not in str(first_err):
            raise

    cache_root = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or (get_real_home() / "Library" / "Caches" / "ms-playwright"))
    candidates: List[Path] = []
    if cache_root.is_dir():
        if headless:
            candidates.extend(sorted(cache_root.glob("chromium_headless_shell-*/chrome-headless-shell*/chrome-headless-shell"), reverse=True))
        candidates.extend(sorted(cache_root.glob("chromium-*/chrome-*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"), reverse=True))
        candidates.extend(sorted(cache_root.glob("chromium-*/chrome-*/chrome"), reverse=True))

    for exe in candidates:
        if exe.is_file():
            try:
                return pw_cm.chromium.launch(headless=headless, executable_path=str(exe))
            except Exception:
                continue

    return pw_cm.chromium.launch(headless=headless, channel="chrome")


# ---------------------------------------------------------------------------
# Secrets & Jev System One Client (TypeSafe direct + OpenRouter fallback)
# ---------------------------------------------------------------------------

def load_keys_from_secrets() -> Dict[str, str]:
    """Safely parse target API key lines from $REAL_HOME/.secrets without executing shell code."""
    wanted = {"JEV_API_KEY", "TYPESAFE_API_KEY", "OPENROUTER_API_KEY"}
    found: Dict[str, str] = {}
    for k in wanted:
        val = os.environ.get(k, "").strip()
        if val:
            found[k] = val

    secrets_path = get_real_home() / ".secrets"
    if len(found) < len(wanted) and secrets_path.is_file():
        try:
            for raw_line in secrets_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                if key in wanted and key not in found:
                    val = val.strip()
                    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                        val = val[1:-1]
                    if val:
                        found[key] = val
        except OSError:
            pass
    return found


class JevClient:
    """Calls TypeSafe Jev System One directly with automatic OpenRouter fallback."""

    TYPESAFE_URL = "https://api.typesafe.ai/v1/systemone"
    OPENROUTER_URL = "https://openrouter.ai/api/v1/systemone"
    OPENROUTER_FALLBACK_URL = "https://openrouter.ai/api/alpha/decisions"
    INPUT_PRICE_PER_1M = 0.042

    def __init__(
        self,
        *,
        provider: str = "auto",
        model_typesafe: str = "jev-latest",
        model_openrouter: str = "typesafe/jev-1.14",
        timeout_seconds: int = 15,
        custom_url: Optional[str] = None,
        enabled: bool = True,
    ) -> None:
        self.provider_mode = provider
        self.model_typesafe = model_typesafe
        self.model_openrouter = model_openrouter
        self.timeout_seconds = timeout_seconds
        self.custom_url = custom_url
        self.enabled = enabled

        keys = load_keys_from_secrets()
        self.typesafe_key = keys.get("JEV_API_KEY") or keys.get("TYPESAFE_API_KEY") or ""
        self.openrouter_key = keys.get("OPENROUTER_API_KEY") or ""

        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.total_latency_ms = 0.0
        self.providers_used: List[str] = []
        self.fallback_events: List[str] = []
        self._typesafe_disabled_reason: Optional[str] = None

    def available_providers(self) -> List[str]:
        if not self.enabled:
            return []
        if self.custom_url:
            return ["custom"]
        if self.provider_mode == "typesafe":
            return ["typesafe"] if self.typesafe_key else []
        if self.provider_mode == "openrouter":
            return ["openrouter"] if self.openrouter_key else []
        # auto: JEV_API_KEY / TYPESAFE_API_KEY first, OpenRouter fallback
        order: List[str] = []
        if self.typesafe_key and not self._typesafe_disabled_reason:
            order.append("typesafe")
        if self.openrouter_key:
            order.append("openrouter")
        return order

    def _post_json(self, url: str, token: str, payload: Dict[str, Any], extra_headers: Optional[Dict[str, str]] = None) -> Tuple[int, Dict[str, Any], str]:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "jev-e2e-runner/1.0",
        }
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return resp.status, json.loads(raw) if raw.strip() else {}, raw
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError:
                parsed = {}
            return err.code, parsed, raw

    def ask(self, state: Any, questions: Dict[str, Any]) -> Dict[str, Any]:
        if not self.enabled:
            raise RuntimeError("Jev disabled (--no-jev).")
        providers = self.available_providers()
        if not providers:
            raise RuntimeError(
                "No Jev API credentials available. Set JEV_API_KEY (or TYPESAFE_API_KEY) "
                "or OPENROUTER_API_KEY in environment or $REAL_HOME/.secrets."
            )

        last_err = ""
        for prov in providers:
            t0 = time.perf_counter()
            if prov == "custom":
                url = self.custom_url or self.TYPESAFE_URL
                model = self.model_typesafe
                token = self.typesafe_key or self.openrouter_key or "mock-key"
                status, data, raw = self._post_json(url, token, {"model": model, "state": state, "questions": questions})
            elif prov == "typesafe":
                status, data, raw = self._post_json(
                    self.TYPESAFE_URL,
                    self.typesafe_key,
                    {"model": self.model_typesafe, "state": state, "questions": questions},
                )
            else:
                extra = {"HTTP-Referer": "https://local.jev-e2e-runner", "X-Title": "jev-e2e-runner"}
                payload = {"model": self.model_openrouter, "state": state, "questions": questions}
                status, data, raw = self._post_json(self.OPENROUTER_URL, self.openrouter_key, payload, extra)
                if status == 404:
                    status, data, raw = self._post_json(self.OPENROUTER_FALLBACK_URL, self.openrouter_key, payload, extra)

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if 200 <= status < 300 and isinstance(data, dict) and "answers" in data:
                self.calls += 1
                self.total_latency_ms += elapsed_ms
                usage = data.get("usage", {}) if isinstance(data.get("usage"), dict) else {}
                self.input_tokens += int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
                self.output_tokens += int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
                if prov not in self.providers_used:
                    self.providers_used.append(prov)
                data["_provider"] = prov
                data["_latency_ms"] = round(elapsed_ms, 1)
                return data

            last_err = f"{prov} HTTP {status}: {raw[:300]}"
            if prov == "typesafe" and status in (401, 402, 403, 429) and self.openrouter_key and self.provider_mode == "auto":
                self._typesafe_disabled_reason = f"HTTP {status}"
                self.fallback_events.append(f"TypeSafe returned HTTP {status}; fell back to OpenRouter.")
                continue
            break

        raise RuntimeError(f"Jev API call failed: {last_err}")

    def telemetry(self) -> Dict[str, Any]:
        est_cost = (self.input_tokens / 1_000_000.0) * self.INPUT_PRICE_PER_1M
        return {
            "enabled": self.enabled,
            "providers_used": self.providers_used,
            "fallback_events": self.fallback_events,
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_latency_ms": round(self.total_latency_ms, 1),
            "avg_latency_ms": round(self.total_latency_ms / self.calls, 1) if self.calls else 0.0,
            "estimated_cost_usd": round(est_cost, 6),
        }


# ---------------------------------------------------------------------------
# Variable interpolation, JSON dot-path helpers & Minimal PDF generator
# ---------------------------------------------------------------------------

VAR_RE = re.compile(r"\{\{([A-Za-z0-9_]+)\}\}")


def build_base_vars() -> Dict[str, str]:
    today = dt.date.today()
    return {
        "TODAY": today.isoformat(),
        "TODAY_PLUS_7": (today + dt.timedelta(days=7)).isoformat(),
        "TODAY_PLUS_14": (today + dt.timedelta(days=14)).isoformat(),
        "TODAY_PLUS_30": (today + dt.timedelta(days=30)).isoformat(),
        "TODAY_PLUS_365": (today + dt.timedelta(days=365)).isoformat(),
        "TIMESTAMP": str(int(time.time())),
    }


def interpolate(obj: Any, variables: Dict[str, str]) -> Any:
    if isinstance(obj, str):
        return VAR_RE.sub(lambda m: variables.get(m.group(1), m.group(0)), obj)
    if isinstance(obj, list):
        return [interpolate(x, variables) for x in obj]
    if isinstance(obj, dict):
        return {k: interpolate(v, variables) for k, v in obj.items()}
    return obj


def resolve_dot_path(data: Any, path: str) -> Tuple[bool, Any]:
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                idx = int(part)
                cur = cur[idx]
            except (ValueError, IndexError):
                return False, None
        else:
            return False, None
    return True, cur


def create_minimal_pdf(dest: Path, label: str = "QA Sample PDF") -> Path:
    """Create a valid minimal single-page PDF file without external libraries."""
    safe_label = re.sub(r"[()\\]", "", label)[:60]
    stream = f"BT /F1 14 Tf 50 750 Td ({safe_label}) Tj ET\n".encode("ascii")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(bytes(buf))
    return dest


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:50] or "case"


# ---------------------------------------------------------------------------
# Jev assertion grading
# ---------------------------------------------------------------------------

def grade_jev_answers(
    q_specs: Dict[str, Dict[str, Any]],
    answers: Dict[str, Any],
    pass_threshold: float,
    fail_threshold: float,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for qname, spec in q_specs.items():
        qtype = spec["type"]
        ans = answers.get(qname, {})
        expect = spec.get("expect")
        verdict = "UNCERTAIN"
        detail = ""
        prob: Optional[float] = None

        if qtype == "noul":
            raw_p = ans.get("noul")
            prob = float(raw_p) if raw_p is not None else None
            if prob is not None:
                if expect is True:
                    verdict = "PASS" if prob >= pass_threshold else ("FAIL" if prob <= fail_threshold else "UNCERTAIN")
                else:
                    verdict = "PASS" if prob <= fail_threshold else ("FAIL" if prob >= pass_threshold else "UNCERTAIN")
                detail = f"noul={prob:.3f} (expect={'true' if expect else 'false'})"
            else:
                detail = f"missing noul answer: {ans}"
        elif qtype == "choice":
            chosen = ans.get("choice")
            probs = ans.get("probabilities", {}) if isinstance(ans.get("probabilities"), dict) else {}
            exp_prob = float(probs.get(expect, 0.0)) if expect in probs else None
            chosen_prob = float(probs.get(chosen, 0.0)) if chosen in probs else None
            prob = chosen_prob
            if chosen == expect and (chosen_prob is None or chosen_prob >= pass_threshold):
                verdict = "PASS"
            elif chosen != expect and (exp_prob is not None and exp_prob <= fail_threshold):
                verdict = "FAIL"
            else:
                verdict = "UNCERTAIN"
            detail = f"choice={chosen!r} (p={chosen_prob:.3f}, expect={expect!r})" if chosen_prob is not None else f"choice={chosen!r} (expect={expect!r})"
        elif qtype == "score":
            got = ans.get("score")
            probs = ans.get("probabilities", {}) if isinstance(ans.get("probabilities"), dict) else {}
            got_prob = float(probs.get(got, 0.0)) if got in probs else None
            prob = got_prob
            allowed = spec.get("expect_in") if isinstance(spec.get("expect_in"), list) else [expect]
            if got in allowed and (got_prob is None or got_prob >= pass_threshold):
                verdict = "PASS"
            elif got not in allowed and (got_prob is None or got_prob >= pass_threshold):
                verdict = "FAIL"
            else:
                verdict = "UNCERTAIN"
            detail = f"score={got!r} (expect={expect!r})"

        results.append(
            {
                "name": qname,
                "type": qtype,
                "instructions": spec.get("instructions", ""),
                "expect": expect,
                "verdict": verdict,
                "probability": prob,
                "detail": detail,
                "raw_answer": ans,
            }
        )
    return results


# ---------------------------------------------------------------------------
# Swagger-style HTML -> PNG API Evidence Card Renderer
# ---------------------------------------------------------------------------

METHOD_COLORS = {
    "GET": ("#2563EB", "#EFF6FF", "#BFDBFE"),
    "POST": ("#15803D", "#F0FDF4", "#BBF7D0"),
    "PUT": ("#B45309", "#FFFBEB", "#FDE68A"),
    "PATCH": ("#7C3AED", "#F5F3FF", "#DDD6FE"),
    "DELETE": ("#B91C1C", "#FEF2F2", "#FECACA"),
}


def format_json_pretty(val: Any, max_chars: int = 3800) -> str:
    if val is None:
        return ""
    if isinstance(val, (dict, list)):
        text = json.dumps(val, indent=2, ensure_ascii=False)
    else:
        text = str(val)
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n... (truncated {len(text) - max_chars} chars)"
    return text


def build_api_card_html(
    *,
    tc_id: str,
    title: str,
    description: str,
    method: str,
    full_url: str,
    headers_summary: Dict[str, str],
    payload: Any,
    status_code: int,
    status_text: str,
    latency_ms: float,
    response_body: Any,
    checks: List[Dict[str, Any]],
    overall_status: str,
) -> str:
    m_upper = method.upper()
    m_fg, m_bg, m_border = METHOD_COLORS.get(m_upper, ("#334155", "#F8FAFC", "#CBD5E1"))
    if 200 <= status_code < 300:
        st_fg, st_bg = "#15803D", "#DCFCE7"
    elif 400 <= status_code < 500:
        st_fg, st_bg = "#B45309", "#FEF3C7"
    else:
        st_fg, st_bg = "#B91C1C", "#FEE2E2"

    ov_fg, ov_bg = ("#15803D", "#DCFCE7") if overall_status == "PASS" else (
        ("#B45309", "#FEF3C7") if overall_status == "UNCERTAIN" else ("#B91C1C", "#FEE2E2")
    )

    # Redact Bearer token values for safe visual evidence
    safe_headers = {}
    for hk, hv in headers_summary.items():
        if hk.lower() == "authorization" and len(hv) > 22:
            safe_headers[hk] = hv[:14] + "••••••" + hv[-4:]
        else:
            safe_headers[hk] = hv

    headers_html = "".join(
        f"<div class='hdr-row'><span class='hdr-k'>{html.escape(k)}:</span> <span class='hdr-v'>{html.escape(str(v))}</span></div>"
        for k, v in safe_headers.items()
    )
    payload_str = format_json_pretty(payload)
    resp_str = format_json_pretty(response_body)

    checks_html = ""
    for ch in checks:
        ok = ch["verdict"] == "PASS"
        icon = "✓" if ok else ("?" if ch["verdict"] == "UNCERTAIN" else "✗")
        cls = "chk-pass" if ok else ("chk-warn" if ch["verdict"] == "UNCERTAIN" else "chk-fail")
        checks_html += f"<div class='chk {cls}'><span class='chk-icon'>{icon}</span> {html.escape(ch['label'])}</div>"

    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 20px;
    background: #F1F5F9;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #0F172A;
  }}
  #api-card {{
    width: 1120px;
    background: #FFFFFF;
    border: 1.5px solid {m_border};
    border-radius: 10px;
    overflow: hidden;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.08);
  }}
  .top-bar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    background: {m_bg};
    border-bottom: 1.5px solid {m_border};
    padding: 12px 18px;
  }}
  .top-left {{
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }}
  .method-pill {{
    background: {m_fg};
    color: #FFFFFF;
    font-weight: 700;
    font-size: 13px;
    padding: 5px 12px;
    border-radius: 5px;
    letter-spacing: 0.4px;
    flex-shrink: 0;
  }}
  .url-text {{
    font-family: Menlo, Monaco, Consolas, monospace;
    font-size: 14px;
    font-weight: 600;
    color: #0F172A;
    word-break: break-all;
  }}
  .status-pill {{
    background: {ov_bg};
    color: {ov_fg};
    font-weight: 700;
    font-size: 12px;
    padding: 5px 12px;
    border-radius: 999px;
    border: 1px solid {ov_fg}33;
    flex-shrink: 0;
  }}
  .meta-bar {{
    padding: 12px 18px;
    border-bottom: 1px solid #E2E8F0;
    background: #FFFFFF;
  }}
  .tc-title {{
    font-size: 15px;
    font-weight: 700;
    color: #1E293B;
    margin-bottom: 4px;
  }}
  .tc-desc {{
    font-size: 13px;
    color: #475569;
    line-height: 1.4;
  }}
  .section {{
    padding: 14px 18px;
    border-bottom: 1px solid #E2E8F0;
  }}
  .section-hdr {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
  }}
  .section-title {{
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.6px;
    color: #334155;
  }}
  .http-badge {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }}
  .code-pill {{
    background: {st_bg};
    color: {st_fg};
    font-family: Menlo, Monaco, Consolas, monospace;
    font-weight: 700;
    font-size: 13px;
    padding: 3px 10px;
    border-radius: 5px;
  }}
  .latency {{
    font-family: Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    color: #64748B;
  }}
  .hdr-box {{
    margin-bottom: 8px;
    padding: 8px 12px;
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    font-family: Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
  }}
  .hdr-k {{ color: #475569; font-weight: 600; }}
  .hdr-v {{ color: #0F172A; }}
  pre {{
    margin: 0;
    padding: 12px 14px;
    background: #0F172A;
    color: #E2E8F0;
    border-radius: 6px;
    font-family: Menlo, Monaco, Consolas, monospace;
    font-size: 12px;
    line-height: 1.45;
    white-space: pre-wrap;
    word-break: break-word;
  }}
  .checks {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    padding: 12px 18px;
    background: #F8FAFC;
  }}
  .chk {{
    font-size: 12px;
    padding: 4px 10px;
    border-radius: 5px;
    font-weight: 500;
  }}
  .chk-pass {{ background: #DCFCE7; color: #166534; }}
  .chk-fail {{ background: #FEE2E2; color: #991B1B; }}
  .chk-warn {{ background: #FEF3C7; color: #92400E; }}
  .chk-icon {{ font-weight: 700; margin-right: 4px; }}
</style>
</head>
<body>
  <div id="api-card">
    <div class="top-bar">
      <div class="top-left">
        <span class="method-pill">{html.escape(m_upper)}</span>
        <span class="url-text">{html.escape(full_url)}</span>
      </div>
      <span class="status-pill">{html.escape(tc_id)} • {html.escape(overall_status)}</span>
    </div>
    <div class="meta-bar">
      <div class="tc-title">{html.escape(title)}</div>
      {f"<div class='tc-desc'>{html.escape(description)}</div>" if description else ""}
    </div>
    <div class="section">
      <div class="section-hdr"><span class="section-title">Request</span></div>
      {f"<div class='hdr-box'>{headers_html}</div>" if headers_html else ""}
      {f"<pre>{html.escape(payload_str)}</pre>" if payload_str else "<div class='tc-desc'>(No request body)</div>"}
    </div>
    <div class="section">
      <div class="section-hdr">
        <span class="section-title">Server Response</span>
        <span class="http-badge">
          <span class="code-pill">{status_code} {html.escape(status_text)}</span>
          <span class="latency">{latency_ms:.0f} ms</span>
        </span>
      </div>
      <pre>{html.escape(resp_str or "(Empty response body)")}</pre>
    </div>
    {f"<div class='checks'>{checks_html}</div>" if checks_html else ""}
  </div>
</body>
</html>"""


def render_api_card_png(browser: Any, card_html: str, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ctx = browser.new_context(viewport={"width": 1200, "height": 900}, device_scale_factor=2)
    try:
        page = ctx.new_page()
        page.set_content(card_html, wait_until="load")
        page.locator("#api-card").screenshot(path=str(out_path))
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# Playwright Element Resolution & Compact State Capture
# ---------------------------------------------------------------------------

INTERACTIVE_JS = """
() => {
  const sel = 'a, button, input, select, textarea, [role="button"], [role="combobox"], [role="textbox"], [role="checkbox"], [role="radio"], [role="tab"], [role="menuitem"], [role="option"]';
  const nodes = Array.from(document.querySelectorAll(sel));
  const out = {};
  let idx = 0;
  for (const el of nodes) {
    const r = el.getBoundingClientRect();
    const style = window.getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || style.visibility === 'hidden' || style.display === 'none') continue;
    el.setAttribute('data-jev-idx', String(idx));
    const tag = el.tagName.toLowerCase();
    const type = el.getAttribute('type') || '';
    const role = el.getAttribute('role') || '';
    const name = el.getAttribute('name') || '';
    const aria = el.getAttribute('aria-label') || '';
    const ph = el.getAttribute('placeholder') || '';
    let label = '';
    if (el.id) {
      const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (lbl) label = (lbl.innerText || '').trim();
    }
    if (!label && el.closest('label')) {
      label = (el.closest('label').innerText || '').trim().slice(0, 60);
    }
    const text = (el.innerText || el.value || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
    const parts = [tag + (type ? `[${type}]` : '') + (role ? `(${role})` : '')];
    if (label) parts.push(`label="${label}"`);
    if (aria) parts.push(`aria="${aria}"`);
    if (text) parts.push(`text="${text}"`);
    if (ph) parts.push(`placeholder="${ph}"`);
    if (name) parts.push(`name="${name}"`);
    if (el.disabled) parts.push('[disabled]');
    out[String(idx)] = parts.join(' ');
    idx += 1;
    if (idx >= 60) break;
  }
  return out;
}
"""

FORM_VALUES_JS = """
() => {
  const fields = Array.from(document.querySelectorAll('input, select, textarea'));
  const lines = [];
  for (const el of fields) {
    const style = window.getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (el.type === 'hidden' || style.display === 'none' || style.visibility === 'hidden' || (r.width === 0 && r.height === 0)) continue;
    let label = '';
    if (el.id) {
      const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (lbl) label = (lbl.innerText || '').trim();
    }
    if (!label) label = el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('name') || el.id || 'unnamed';
    const tag = el.tagName.toLowerCase();
    const kind = tag === 'input' ? `input[${el.type || 'text'}]` : tag;
    let val = '';
    if (tag === 'select') {
      const opt = el.options[el.selectedIndex];
      val = opt ? `${el.value} (${opt.text.trim()})` : el.value;
    } else if (el.type === 'checkbox' || el.type === 'radio') {
      val = el.checked ? 'checked' : 'unchecked';
    } else if (el.type === 'password') {
      val = el.value ? '***' : '';
    } else {
      val = el.value ?? '';
    }
    const flags = [];
    if (el.disabled) flags.push('disabled');
    if (el.readOnly) flags.push('readonly');
    lines.push(`- ${label} (${kind}${flags.length ? ', ' + flags.join(',') : ''}): ${JSON.stringify(val)}`);
    if (lines.length >= 80) break;
  }
  return lines.join('\\n');
}
"""

HYGIENE_JS = """
() => {
  const brokenImgs = Array.from(document.querySelectorAll('img'))
    .filter(img => {
      const s = window.getComputedStyle(img);
      return s.display !== 'none' && (!img.getAttribute('src') || (img.complete && img.naturalWidth === 0));
    })
    .map(img => img.getAttribute('src') || '(empty src)')
    .slice(0, 10);

  const text = (document.body && document.body.innerText) ? document.body.innerText : '';
  const i18nRe = /\\b(?:transaction|master|common|validation|auth|messages|menu|setting|report)\\.[A-Za-z0-9_.-]{2,}/g;
  const matches = Array.from(new Set(text.match(i18nRe) || [])).slice(0, 15);
  return { brokenImgs, rawI18n: matches };
}
"""


def find_locator(
    page: Any,
    *,
    action: str,
    selector: Optional[str],
    target: Optional[str],
    jev_fallback: bool,
    jev_client: JevClient,
) -> Tuple[Any, str]:
    """Resolve a Playwright locator: explicit selector -> smart locators -> Jev choice fallback."""
    if selector:
        loc = page.locator(selector).first
        try:
            if loc.count() > 0:
                return loc, f"selector:{selector}"
        except Exception:
            pass

    if target:
        candidates = []
        if action in ("fill", "type", "select", "combobox", "upload"):
            candidates.extend([
                ("label", page.get_by_label(target, exact=False).first),
                ("placeholder", page.get_by_placeholder(target, exact=False).first),
                ("role:textbox", page.get_by_role("textbox", name=target).first),
                ("role:combobox", page.get_by_role("combobox", name=target).first),
            ])
        if action in ("click", "hover", "scroll_to"):
            candidates.extend([
                ("role:button", page.get_by_role("button", name=target).first),
                ("role:link", page.get_by_role("link", name=target).first),
                ("role:tab", page.get_by_role("tab", name=target).first),
                ("text", page.get_by_text(target, exact=False).first),
            ])
        if action in ("check", "uncheck"):
            candidates.extend([
                ("role:checkbox", page.get_by_role("checkbox", name=target).first),
                ("role:radio", page.get_by_role("radio", name=target).first),
                ("label", page.get_by_label(target, exact=False).first),
            ])
        for strategy, loc in candidates:
            try:
                if loc.count() > 0 and loc.is_visible():
                    return loc, f"smart:{strategy}"
            except Exception:
                continue

    if jev_fallback and target and jev_client.available_providers():
        elem_map = page.evaluate(INTERACTIVE_JS)
        if isinstance(elem_map, dict) and len(elem_map) >= 2:
            criteria = {k: v for k, v in elem_map.items()}
            criteria["none"] = "No matching element on the page"
            resp = jev_client.ask(
                state=f"Page URL: {page.url}\nPage Title: {page.title()}\nGoal action: {action} on '{target}'",
                questions={
                    "element": {
                        "type": "choice",
                        "instructions": f"Pick the interactive element matching action '{action}' for target '{target}'.",
                        "criteria": criteria,
                    }
                },
            )
            chosen = resp.get("answers", {}).get("element", {}).get("choice")
            if chosen and chosen != "none" and chosen in elem_map:
                loc = page.locator(f'[data-jev-idx="{chosen}"]').first
                if loc.count() > 0:
                    return loc, f"jev-choice:{chosen}"

    raise RuntimeError(f"Could not locate target={target!r} selector={selector!r} for action={action!r}")


def extract_page_state(page: Any, max_chars: int = 12000) -> str:
    url = page.url
    try:
        title = page.title()
    except Exception:
        title = ""
    aria = ""
    try:
        aria = page.locator("body").aria_snapshot()
    except Exception:
        try:
            aria = page.locator("body").inner_text()
        except Exception:
            aria = ""
    try:
        form_values = page.evaluate(FORM_VALUES_JS)
    except Exception:
        form_values = ""

    parts = [f"URL: {url}", f"Title: {title}"]
    if form_values:
        parts.append(f"FORM_VALUES:\n{form_values}")
    if aria:
        parts.append(f"ARIA_SNAPSHOT:\n{aria}")
    full = "\n\n".join(parts)
    if len(full) > max_chars:
        full = full[:max_chars] + "\n...[truncated]"
    return full


# ---------------------------------------------------------------------------
# Execution Engines: DB checks, API TCs, Web TCs
# ---------------------------------------------------------------------------

def run_db_checks(db_checks: List[Dict[str, Any]], variables: Dict[str, str]) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for chk in db_checks:
        label = chk.get("label", "DB check")
        cmd = interpolate(chk["cmd"], variables)
        exp_exit = int(chk.get("expect_exit_code", 0))
        exp_contains = [str(interpolate(x, variables)) for x in chk.get("expect_contains", [])]
        exp_not_contains = [str(interpolate(x, variables)) for x in chk.get("expect_not_contains", [])]

        proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        failures: List[str] = []
        if proc.returncode != exp_exit:
            failures.append(f"exit={proc.returncode} (expected {exp_exit})")
        for sub in exp_contains:
            if sub not in combined:
                failures.append(f"missing {sub!r}")
        for sub in exp_not_contains:
            if sub in combined:
                failures.append(f"unexpected {sub!r}")

        results.append(
            {
                "label": label,
                "verdict": "PASS" if not failures else "FAIL",
                "detail": "OK" if not failures else "; ".join(failures),
                "output_snippet": combined[:400],
            }
        )
    return results


def eval_api_deterministic(
    det_specs: List[Dict[str, Any]],
    *,
    status_code: int,
    headers: Dict[str, str],
    parsed_json: Any,
    raw_body: str,
    variables: Dict[str, str],
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    headers_lc = {k.lower(): v for k, v in headers.items()}
    for spec in det_specs:
        s = interpolate(spec, variables)
        atype = s["type"]
        ok = False
        label = atype
        detail = ""

        if atype == "status":
            if "equals" in s:
                exp = int(s["equals"])
                ok = status_code == exp
                label = f"HTTP status == {exp}"
                detail = f"got {status_code}"
            elif "in" in s:
                allowed = [int(x) for x in s["in"]]
                ok = status_code in allowed
                label = f"HTTP status in {allowed}"
                detail = f"got {status_code}"
        elif atype == "json_path":
            path = s["path"]
            found, val = resolve_dot_path(parsed_json, path)
            if "equals" in s:
                ok = found and val == s["equals"]
                label = f"{path} == {s['equals']!r}"
                detail = f"got {val!r}" if found else "path not found"
            elif "not_equals" in s:
                ok = found and val != s["not_equals"]
                label = f"{path} != {s['not_equals']!r}"
                detail = f"got {val!r}" if found else "path not found"
            elif "contains" in s:
                ok = found and str(s["contains"]) in str(val)
                label = f"{path} contains {s['contains']!r}"
                detail = f"got {val!r}" if found else "path not found"
            elif "exists" in s:
                ok = found == bool(s["exists"])
                label = f"{path} exists={s['exists']}"
                detail = f"found={found}"
            elif "is_null" in s:
                ok = found and ((val is None) == bool(s["is_null"]))
                label = f"{path} is_null={s['is_null']}"
                detail = f"got {val!r}" if found else "path not found"
            elif "type" in s:
                type_map = {"string": str, "number": (int, float), "bool": bool, "list": list, "dict": dict}
                expected_cls = type_map.get(s["type"])
                ok = found and expected_cls is not None and isinstance(val, expected_cls)
                label = f"{path} is {s['type']}"
                detail = f"got {type(val).__name__}" if found else "path not found"
        elif atype == "body_contains":
            needle = str(s["value"])
            hay = raw_body.lower() if s.get("ignore_case") else raw_body
            cmp = needle.lower() if s.get("ignore_case") else needle
            ok = cmp in hay
            label = f"body contains {needle!r}"
            detail = "matched" if ok else "not found"
        elif atype == "body_not_contains":
            needle = str(s["value"])
            hay = raw_body.lower() if s.get("ignore_case") else raw_body
            cmp = needle.lower() if s.get("ignore_case") else needle
            ok = cmp not in hay
            label = f"body excludes {needle!r}"
            detail = "excluded" if ok else "unexpectedly found"
        elif atype == "header_contains":
            hk = str(s["header"]).lower()
            val = headers_lc.get(hk, "")
            ok = str(s["value"]).lower() in val.lower()
            label = f"header {s['header']} contains {s['value']!r}"
            detail = f"got {val!r}"

        out.append({"label": label, "verdict": "PASS" if ok else "FAIL", "detail": detail})
    return out


def run_api_tc(
    tc: Dict[str, Any],
    *,
    base_url: str,
    variables: Dict[str, str],
    jev_client: JevClient,
    jev_cfg: Dict[str, Any],
    browser: Any,
    screenshots_dir: Path,
    api_evidence_mode: str,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    req_spec = interpolate(tc["request"], variables)
    method = str(req_spec.get("method", "GET")).upper()
    raw_url = str(req_spec["url"])
    full_url = raw_url if raw_url.startswith(("http://", "https://")) else base_url.rstrip("/") + "/" + raw_url.lstrip("/")
    query = req_spec.get("query")
    if isinstance(query, dict) and query:
        sep = "&" if "?" in full_url else "?"
        full_url = full_url + sep + urllib.parse.urlencode(query)

    headers = {str(k): str(v) for k, v in (req_spec.get("headers") or {}).items()}
    payload = req_spec.get("payload")
    body_bytes: Optional[bytes] = None
    if payload is not None:
        if isinstance(payload, (dict, list)):
            body_bytes = json.dumps(payload).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        else:
            body_bytes = str(payload).encode("utf-8")
    headers.setdefault("Accept", "application/json")

    req = urllib.request.Request(full_url, data=body_bytes, headers=headers, method=method)
    timeout = int(req_spec.get("timeout_seconds", 20))

    http_t0 = time.perf_counter()
    status_code = 0
    status_text = ""
    resp_headers: Dict[str, str] = {}
    raw_body = ""
    error_msg = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = resp.status
            status_text = getattr(resp, "reason", "") or ""
            resp_headers = dict(resp.headers.items())
            raw_body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        status_code = err.code
        status_text = getattr(err, "reason", "") or ""
        resp_headers = dict(err.headers.items()) if err.headers else {}
        raw_body = err.read().decode("utf-8", errors="replace")
    except Exception as exc:
        error_msg = str(exc)
    http_ms = (time.perf_counter() - http_t0) * 1000.0

    parsed_json: Any = None
    if raw_body.strip():
        try:
            parsed_json = json.loads(raw_body)
        except json.JSONDecodeError:
            parsed_json = None

    # Capture runtime variables
    captured: Dict[str, str] = {}
    for var_name, dot_path in (tc.get("capture") or {}).items():
        if parsed_json is not None:
            found, val = resolve_dot_path(parsed_json, str(dot_path))
            if found and val is not None:
                variables[var_name] = str(val)
                captured[var_name] = str(val)

    assertions = tc.get("assertions") or {}
    det_results = (
        [{"label": "HTTP transport", "verdict": "FAIL", "detail": error_msg}]
        if error_msg
        else eval_api_deterministic(
            assertions.get("deterministic", []),
            status_code=status_code,
            headers=resp_headers,
            parsed_json=parsed_json,
            raw_body=raw_body,
            variables=variables,
        )
    )

    jev_results: List[Dict[str, Any]] = []
    jev_q = assertions.get("jev") or {}
    if jev_q and not error_msg:
        if jev_client.available_providers():
            q_payload = {
                k: {kk: vv for kk, vv in v.items() if kk not in ("expect", "expect_in")}
                for k, v in interpolate(jev_q, variables).items()
            }
            state_str = f"HTTP {method} {full_url}\nStatus: {status_code} {status_text}\nResponse:\n{raw_body[:jev_cfg.get('max_state_chars', 12000)]}"
            try:
                jresp = jev_client.ask(state=state_str, questions=q_payload)
                jev_results = grade_jev_answers(
                    interpolate(jev_q, variables),
                    jresp.get("answers", {}),
                    float(jev_cfg.get("pass_threshold", 0.85)),
                    float(jev_cfg.get("fail_threshold", 0.15)),
                )
            except Exception as exc:
                jev_results = [{"name": "jev_error", "type": "error", "verdict": "UNCERTAIN", "detail": str(exc)}]
        else:
            jev_results = [{"name": k, "type": v.get("type"), "verdict": "UNCERTAIN", "detail": "Jev skipped"} for k, v in jev_q.items()]

    db_results = run_db_checks(tc.get("db_checks") or [], variables)

    all_verdicts = [r["verdict"] for r in det_results] + [r["verdict"] for r in jev_results] + [r["verdict"] for r in db_results]
    if error_msg or "FAIL" in all_verdicts:
        overall = "FAIL"
    elif "UNCERTAIN" in all_verdicts:
        overall = "UNCERTAIN"
    else:
        overall = "PASS"

    shot_cfg = tc.get("screenshot") or {}
    should_render_card = api_evidence_mode in ("card", "both") and shot_cfg.get("render_api_card", True)
    saved_screenshot: Optional[str] = None
    if should_render_card and browser is not None:
        base_fn = shot_cfg.get("filename") or f"{slugify(tc['id'])}_{slugify(tc['title'])}.png"
        if overall == "FAIL" and not base_fn.endswith("_FAIL.png"):
            base_fn = re.sub(r"\.png$", "_FAIL.png", base_fn)
        card_checks = det_results + [{"label": f"jev:{r['name']} ({r['detail']})", "verdict": r["verdict"]} for r in jev_results] + db_results
        card_html = build_api_card_html(
            tc_id=tc["id"],
            title=tc["title"],
            description=tc.get("description", ""),
            method=method,
            full_url=full_url,
            headers_summary=headers,
            payload=payload,
            status_code=status_code,
            status_text=status_text,
            latency_ms=http_ms,
            response_body=parsed_json if parsed_json is not None else raw_body,
            checks=card_checks,
            overall_status=overall,
        )
        render_api_card_png(browser, card_html, screenshots_dir / base_fn)
        saved_screenshot = f"screenshots/{base_fn}"

    return {
        "id": tc["id"],
        "title": tc["title"],
        "mode": "jev",
        "kind": "api",
        "account": tc.get("account"),
        "description": tc.get("description", ""),
        "status": overall,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "api": {
            "method": method,
            "url": full_url,
            "request_headers": {k: ("Bearer ***" if k.lower() == "authorization" else v) for k, v in headers.items()},
            "request_payload": payload,
            "status_code": status_code,
            "status_text": status_text,
            "latency_ms": round(http_ms, 1),
            "response_body": parsed_json if parsed_json is not None else raw_body[:3000],
            "transport_error": error_msg,
        },
        "captured": captured,
        "deterministic_assertions": det_results,
        "jev_assertions": jev_results,
        "db_checks": db_results,
        "screenshot": saved_screenshot,
        "screenshot_caption": shot_cfg.get("caption") or f"{tc['id']} — API Exchange: {method} {raw_url} ({status_code})",
        "hygiene": [],
    }


def ensure_account_session(
    browser: Any,
    account_key: str,
    account_cfg: Dict[str, Any],
    login_flow: Dict[str, Any],
    base_url: str,
    viewport: Dict[str, int],
    session_cache: Dict[str, Any],
) -> Any:
    if account_key in session_cache:
        return session_cache[account_key]

    ctx = browser.new_context(viewport=viewport)
    try:
        page = ctx.new_page()
        login_url = login_flow.get("url", "/login")
        full_login = login_url if login_url.startswith(("http://", "https://")) else base_url.rstrip("/") + "/" + login_url.lstrip("/")
        page.goto(full_login, wait_until="domcontentloaded", timeout=20000)
        page.locator(login_flow.get("email_selector", "input[type='email'], input[name='email']")).first.fill(str(account_cfg["email"]))
        page.locator(login_flow.get("password_selector", "input[type='password'], input[name='password']")).first.fill(str(account_cfg["password"]))
        page.locator(login_flow.get("submit_selector", "button[type='submit']")).first.click()
        wait_not = login_flow.get("wait_url_not", "/login")
        try:
            page.wait_for_function(f"() => !window.location.href.includes({json.dumps(wait_not)})", timeout=15000)
        except Exception:
            pass
        post_ms = int(login_flow.get("post_login_wait_ms", 600))
        if post_ms > 0:
            page.wait_for_timeout(post_ms)
        state = ctx.storage_state()
        session_cache[account_key] = state
        return state
    finally:
        ctx.close()


def run_web_tc(
    tc: Dict[str, Any],
    *,
    browser: Any,
    base_url: str,
    viewport: Dict[str, int],
    accounts: Dict[str, Any],
    login_flow: Dict[str, Any],
    session_cache: Dict[str, Any],
    upload_dir: Path,
    variables: Dict[str, str],
    jev_client: JevClient,
    jev_cfg: Dict[str, Any],
    screenshots_dir: Path,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    acct_key = tc.get("account")
    storage_state = None
    if acct_key:
        storage_state = ensure_account_session(
            browser, acct_key, accounts[acct_key], login_flow, base_url, viewport, session_cache
        )

    ctx = browser.new_context(viewport=viewport, storage_state=storage_state)
    page = ctx.new_page()
    page.set_default_timeout(15000)

    allow_errors = set(int(x) for x in tc.get("allow_http_errors", []))
    network_log: List[Dict[str, Any]] = []
    hygiene: List[Dict[str, str]] = []

    def on_console(msg: Any) -> None:
        mtype = msg.type
        if mtype not in ("error", "warning"):
            return
        text = msg.text or ""
        if any(noise in text for noise in ("[vite]", "Download the Vue Devtools", "HMR", "DevTools failed to load")):
            return
        hygiene.append({"severity": "Error" if mtype == "error" else "Warning", "tc": tc["id"], "route": page.url, "message": text[:280]})

    def on_pageerror(err: Any) -> None:
        hygiene.append({"severity": "Error", "tc": tc["id"], "route": page.url, "message": f"Uncaught: {str(err)[:260]}"})

    def on_response(resp: Any) -> None:
        entry = {"url": resp.url, "method": resp.request.method, "status": resp.status}
        network_log.append(entry)
        if resp.status >= 400 and resp.status not in allow_errors:
            hygiene.append({"severity": "Error", "tc": tc["id"], "route": page.url, "message": f"HTTP {resp.status} {resp.request.method} {resp.url}"})

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("response", on_response)

    step_error = ""
    step_trace: List[str] = []
    captured: Dict[str, str] = {}
    try:
        for idx, raw_step in enumerate(tc.get("steps") or []):
            st = interpolate(raw_step, variables)
            act = st["action"]
            sel = st.get("selector")
            tgt = st.get("target")
            jev_fb = bool(st.get("jev_fallback", True))

            if act == "goto":
                raw_u = str(st["url"])
                u = raw_u if raw_u.startswith(("http://", "https://")) else base_url.rstrip("/") + "/" + raw_u.lstrip("/")
                page.goto(u, wait_until=st.get("wait_until", "domcontentloaded"), timeout=25000)
                step_trace.append(f"goto {u}")
            elif act == "clear_network_log":
                network_log.clear()
                step_trace.append("clear_network_log")
            elif act == "reload":
                page.reload(wait_until=st.get("wait_until", "domcontentloaded"), timeout=25000)
                step_trace.append("reload")
            elif act == "wait":
                page.wait_for_timeout(int(st.get("ms", 500)))
                step_trace.append(f"wait {st.get('ms', 500)}ms")
            elif act == "wait_for_network_idle":
                try:
                    page.wait_for_load_state("networkidle", timeout=int(st.get("timeout_ms", 10000)))
                except Exception:
                    pass
                step_trace.append("wait_for_network_idle")
            elif act == "wait_for_selector":
                page.locator(st["selector"]).first.wait_for(
                    state=st.get("state", "visible"), timeout=int(st.get("timeout_ms", 10000))
                )
                step_trace.append(f"wait_for_selector {st['selector']}")
            elif act == "wait_for_text":
                page.get_by_text(str(st["text"]), exact=False).first.wait_for(
                    state="visible", timeout=int(st.get("timeout_ms", 10000))
                )
                step_trace.append(f"wait_for_text {st['text']!r}")
            elif act == "click":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.click(force=bool(st.get("force", False)))
                step_trace.append(f"click {tgt or sel} ({via})")
            elif act == "fill":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.fill(str(st.get("value", "")))
                step_trace.append(f"fill {tgt or sel} ({via})")
            elif act == "type":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.click()
                loc.type(str(st.get("value", "")), delay=int(st.get("delay_ms", 30)))
                step_trace.append(f"type {tgt or sel} ({via})")
            elif act == "select":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                if "label" in st:
                    loc.select_option(label=str(st["label"]))
                else:
                    loc.select_option(value=str(st["value"]))
                step_trace.append(f"select {tgt or sel}={st.get('value') or st.get('label')} ({via})")
            elif act == "combobox":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.click()
                val = str(st.get("value", ""))
                if val:
                    page.keyboard.type(val, delay=20)
                    page.wait_for_timeout(250)
                opt_text = st.get("option_text") or val
                if st.get("press_enter", False):
                    page.keyboard.press("Enter")
                else:
                    opt = page.get_by_role("option", name=str(opt_text)).first
                    if opt.count() > 0:
                        opt.click()
                    else:
                        page.get_by_text(str(opt_text), exact=False).last.click()
                step_trace.append(f"combobox {tgt or sel}={val} ({via})")
            elif act == "check":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.check()
                step_trace.append(f"check {tgt or sel} ({via})")
            elif act == "uncheck":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.uncheck()
                step_trace.append(f"uncheck {tgt or sel} ({via})")
            elif act == "upload":
                fname = str(st["file"])
                fpath = Path(fname) if Path(fname).is_absolute() else (upload_dir / fname)
                if not fpath.is_file():
                    create_minimal_pdf(fpath, label=fname)
                if sel:
                    loc = page.locator(sel).first
                    via = f"selector:{sel}"
                else:
                    file_inputs = page.locator("input[type='file']")
                    if file_inputs.count() == 1:
                        loc, via = file_inputs.first, "single-file-input"
                    else:
                        loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.set_input_files(str(fpath))
                step_trace.append(f"upload {fpath.name} ({via})")
            elif act == "press":
                if sel or tgt:
                    loc, _ = find_locator(page, action="click", selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                    loc.press(str(st["key"]))
                else:
                    page.keyboard.press(str(st["key"]))
                step_trace.append(f"press {st['key']}")
            elif act == "hover":
                loc, via = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                loc.hover()
                step_trace.append(f"hover {tgt or sel} ({via})")
            elif act == "scroll_to":
                if "y" in st:
                    page.evaluate(f"window.scrollTo(0, {int(st['y'])})")
                else:
                    loc, _ = find_locator(page, action=act, selector=sel, target=tgt, jev_fallback=jev_fb, jev_client=jev_client)
                    loc.scroll_into_view_if_needed()
                step_trace.append(f"scroll_to {st.get('y') or tgt or sel}")
            elif act == "capture_url_regex":
                m = re.search(str(st["pattern"]), page.url)
                if m:
                    val = m.group(int(st.get("group", 1)))
                    variables[st["var"]] = val
                    captured[st["var"]] = val
                    step_trace.append(f"capture {st['var']}={val}")
            elif act == "capture_text":
                txt = page.locator(st["selector"]).first.inner_text().strip()
                if st.get("regex"):
                    m = re.search(str(st["regex"]), txt)
                    if m:
                        txt = m.group(1) if m.groups() else m.group(0)
                variables[st["var"]] = txt
                captured[st["var"]] = txt
                step_trace.append(f"capture {st['var']}={txt}")
    except Exception as exc:
        step_error = f"Step failed: {exc}"

    # DOM hygiene check (broken images + raw i18n keys)
    try:
        dom_hyg = page.evaluate(HYGIENE_JS)
        for img_src in dom_hyg.get("brokenImgs", []):
            hygiene.append({"severity": "Warning", "tc": tc["id"], "route": page.url, "message": f"Broken <img>: {img_src}"})
        for key in dom_hyg.get("rawI18n", []):
            hygiene.append({"severity": "Warning", "tc": tc["id"], "route": page.url, "message": f"Raw untranslated i18n key visible: '{key}'"})
    except Exception:
        pass

    # Deterministic Web assertions
    det_results: List[Dict[str, Any]] = []
    if step_error:
        det_results.append({"label": "Step execution", "verdict": "FAIL", "detail": step_error})

    assertions = tc.get("assertions") or {}
    for raw_a in assertions.get("deterministic", []):
        a = interpolate(raw_a, variables)
        atype = a["type"]
        ok = False
        label = atype
        detail = ""
        try:
            if atype == "url_contains":
                ok = str(a["value"]) in page.url
                label = f"URL contains {a['value']!r}"
                detail = page.url
            elif atype == "url_not_contains":
                ok = str(a["value"]) not in page.url
                label = f"URL excludes {a['value']!r}"
                detail = page.url
            elif atype == "text_visible":
                ok = page.get_by_text(str(a["value"]), exact=False).first.is_visible()
                label = f"Text visible: {a['value']!r}"
                detail = "visible" if ok else "not visible"
            elif atype == "text_hidden":
                loc = page.get_by_text(str(a["value"]), exact=False).first
                ok = loc.count() == 0 or not loc.is_visible()
                label = f"Text hidden: {a['value']!r}"
                detail = "hidden" if ok else "still visible"
            elif atype == "selector_visible":
                ok = page.locator(a["selector"]).first.is_visible()
                label = f"Selector visible: {a['selector']}"
                detail = "visible" if ok else "not visible"
            elif atype == "selector_hidden":
                loc = page.locator(a["selector"]).first
                ok = loc.count() == 0 or not loc.is_visible()
                label = f"Selector hidden: {a['selector']}"
                detail = "hidden" if ok else "still visible"
            elif atype == "selector_disabled":
                ok = page.locator(a["selector"]).first.is_disabled()
                label = f"Selector disabled: {a['selector']}"
                detail = "disabled" if ok else "enabled"
            elif atype == "selector_enabled":
                ok = page.locator(a["selector"]).first.is_enabled()
                label = f"Selector enabled: {a['selector']}"
                detail = "enabled" if ok else "disabled"
            elif atype == "input_value":
                val = page.locator(a["selector"]).first.input_value()
                if "equals" in a:
                    ok = val == str(a["equals"])
                    label = f"input({a['selector']}) == {a['equals']!r}"
                else:
                    ok = str(a.get("contains", "")) in val
                    label = f"input({a['selector']}) contains {a.get('contains')!r}"
                detail = f"got {val!r}"
            elif atype == "no_network_match":
                pat = str(a["pattern"])
                hits = [r for r in network_log if re.search(pat, r["url"]) and (not a.get("method") or r["method"] == a["method"].upper())]
                ok = len(hits) == 0
                label = f"Zero network requests matching {pat!r}"
                detail = "0 requests" if ok else f"{len(hits)} matched ({hits[0]['url']})"
            elif atype == "network_match":
                pat = str(a["pattern"])
                hits = [
                    r for r in network_log
                    if re.search(pat, r["url"])
                    and (not a.get("method") or r["method"] == a["method"].upper())
                    and (not a.get("status") or r["status"] == int(a["status"]))
                ]
                ok = len(hits) > 0
                label = f"Network request matching {pat!r}"
                detail = f"{len(hits)} matched"
        except Exception as exc:
            ok = False
            detail = f"error: {exc}"
        det_results.append({"label": label, "verdict": "PASS" if ok else "FAIL", "detail": detail})

    # Parallel Jev semantic UI assertions
    jev_results: List[Dict[str, Any]] = []
    jev_q = assertions.get("jev") or {}
    if jev_q and not step_error:
        if jev_client.available_providers():
            page_state = extract_page_state(page, max_chars=int(jev_cfg.get("max_state_chars", 12000)))
            interp_q = interpolate(jev_q, variables)
            q_payload = {
                k: {kk: vv for kk, vv in v.items() if kk not in ("expect", "expect_in")}
                for k, v in interp_q.items()
            }
            try:
                jresp = jev_client.ask(state=page_state, questions=q_payload)
                jev_results = grade_jev_answers(
                    interp_q,
                    jresp.get("answers", {}),
                    float(jev_cfg.get("pass_threshold", 0.85)),
                    float(jev_cfg.get("fail_threshold", 0.15)),
                )
            except Exception as exc:
                jev_results = [{"name": "jev_error", "type": "error", "verdict": "UNCERTAIN", "detail": str(exc)}]
        else:
            jev_results = [{"name": k, "type": v.get("type"), "verdict": "UNCERTAIN", "detail": "Jev skipped"} for k, v in jev_q.items()]

    # DB checks
    db_results = run_db_checks(tc.get("db_checks") or [], variables)

    all_verdicts = [r["verdict"] for r in det_results] + [r["verdict"] for r in jev_results] + [r["verdict"] for r in db_results]
    if step_error or "FAIL" in all_verdicts:
        overall = "FAIL"
    elif "UNCERTAIN" in all_verdicts:
        overall = "UNCERTAIN"
    else:
        overall = "PASS"

    # Screenshot capture
    shot_cfg = tc.get("screenshot") or {}
    base_fn = shot_cfg.get("filename") or f"{slugify(tc['id'])}_{slugify(tc['title'])}.png"
    if overall == "FAIL" and not base_fn.endswith("_FAIL.png"):
        base_fn = re.sub(r"\.png$", "_FAIL.png", base_fn)
    try:
        if shot_cfg.get("scroll_to"):
            page.locator(str(shot_cfg["scroll_to"])).first.scroll_into_view_if_needed()
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshots_dir / base_fn), full_page=bool(shot_cfg.get("full_page", False)))
        saved_shot = f"screenshots/{base_fn}"
    except Exception:
        saved_shot = None

    final_url = page.url
    ctx.close()

    return {
        "id": tc["id"],
        "title": tc["title"],
        "mode": "jev",
        "kind": "web",
        "account": acct_key,
        "description": tc.get("description", ""),
        "url": final_url,
        "status": overall,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "step_trace": step_trace,
        "captured": captured,
        "deterministic_assertions": det_results,
        "jev_assertions": jev_results,
        "db_checks": db_results,
        "screenshot": saved_shot,
        "screenshot_caption": shot_cfg.get("caption") or f"{tc['id']} — {tc['title']}",
        "hygiene": hygiene,
    }


# ---------------------------------------------------------------------------
# Report Generator (`e2e-qa-report.md` + `e2e-qa-report.docx`)
# ---------------------------------------------------------------------------

def generate_markdown_report(
    plan: Dict[str, Any],
    results_doc: Dict[str, Any],
    api_evidence_mode: str,
) -> str:
    meta = plan.get("meta", {})
    telem = results_doc["telemetry"]
    summary = results_doc["summary"]
    lines: List[str] = []

    lines.append(f"# E2E QA Execution Report — {meta.get('title', 'Jev E2E Run')}")
    lines.append("")
    if meta.get("checklist_file"):
        lines.append(f"- **Checklist Source**: [{meta['checklist_file']}]({meta['checklist_file']}) + [e2e-jev.json](e2e-jev.json)")
    lines.append(f"- **Project / Plan / Phase**: `{meta.get('project', '-')}` / `{meta.get('plan', '-')}` / `{meta.get('phase', '-')}`")
    if meta.get("branch"):
        lines.append(f"- **Branch Tested**: `{meta['branch']}`")
    lines.append(f"- **Target Origin**: `{meta.get('base_url', '-')}`")
    lines.append(f"- **Execution Date**: `{results_doc['executed_at'][:10]}`")
    lines.append(
        f"- **Runner & Performance**: `jev-e2e-runner` (Playwright + Direct HTTP + Jev System One) — "
        f"**{results_doc['total_elapsed_seconds']:.1f}s** total | "
        f"Provider: `{', '.join(telem['providers_used']) or 'none (deterministic)'}` | "
        f"Jev calls: `{telem['calls']}` (avg `{telem['avg_latency_ms']:.0f}ms`, "
        f"`{telem['input_tokens']}` input tokens, est. `${telem['estimated_cost_usd']:.5f}`)"
    )
    if results_doc.get("preflight_notes"):
        lines.append(f"- **Pre-Flight Notes**: {'; '.join(results_doc['preflight_notes'])}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## Executive Summary")
    lines.append("")
    lines.append("| Suite | Scope | Overall Result | Key Findings |")
    lines.append("|---|---|---|---|")

    for suite in results_doc["suites"]:
        tcs = suite["test_cases"]
        p_cnt = sum(1 for t in tcs if t["status"] == "PASS")
        f_cnt = sum(1 for t in tcs if t["status"] == "FAIL")
        u_cnt = sum(1 for t in tcs if t["status"] == "UNCERTAIN")
        b_cnt = sum(1 for t in tcs if t["status"] == "PENDING_BROWSER")
        total = len(tcs)
        if f_cnt:
            badge = f"**FAIL ({f_cnt} failed)** ({p_cnt}/{total})"
        elif u_cnt or b_cnt:
            badge = f"**PARTIAL** ({p_cnt}/{total})"
        else:
            badge = f"**PASS** ({p_cnt}/{total})"
        notes: List[str] = []
        if f_cnt:
            notes.append(f"Failed: {', '.join(t['id'] for t in tcs if t['status'] == 'FAIL')}")
        if u_cnt:
            notes.append(f"Uncertain (review): {', '.join(t['id'] for t in tcs if t['status'] == 'UNCERTAIN')}")
        if b_cnt:
            notes.append(f"Pending `/browser`: {', '.join(t['id'] for t in tcs if t['status'] == 'PENDING_BROWSER')}")
        if not notes:
            notes.append(f"All {total} test case(s) passed.")
        lines.append(f"| **{suite['id']}** | {suite['title']} | {badge} | {' · '.join(notes)} |")

    lines.append("")

    # Callouts for FAIL / UNCERTAIN / PENDING_BROWSER
    failed_tcs = [t for s in results_doc["suites"] for t in s["test_cases"] if t["status"] == "FAIL"]
    uncertain_tcs = [t for s in results_doc["suites"] for t in s["test_cases"] if t["status"] == "UNCERTAIN"]
    pending_tcs = [t for s in results_doc["suites"] for t in s["test_cases"] if t["status"] == "PENDING_BROWSER"]

    for idx, ft in enumerate(failed_tcs, 1):
        reasons = [
            f"{a['label']}: {a['detail']}" for a in ft.get("deterministic_assertions", []) if a["verdict"] == "FAIL"
        ] + [
            f"jev:{a['name']} ({a['detail']})" for a in ft.get("jev_assertions", []) if a["verdict"] == "FAIL"
        ] + [
            f"db:{a['label']} ({a['detail']})" for a in ft.get("db_checks", []) if a["verdict"] == "FAIL"
        ]
        lines.append("> [!CAUTION]")
        lines.append(f"> **Defect {idx} ({ft['id']} — {ft['title']}):**")
        lines.append(f"> {' ; '.join(reasons) or 'Assertion failed.'}")
        lines.append("")

    if uncertain_tcs or pending_tcs:
        lines.append("> [!WARNING]")
        lines.append("> **Escalations Requiring `/browser` or Visual Review:**")
        if uncertain_tcs:
            lines.append(f"> - **Uncertain Jev confidence**: {', '.join(t['id'] for t in uncertain_tcs)} — inspect saved screenshots or re-check in `/browser`.")
        if pending_tcs:
            lines.append(f"> - **Browser-only TCs (`PENDING_BROWSER`)**: {', '.join(t['id'] for t in pending_tcs)} — run `/e2e-runner` Hybrid Mode to complete.")
        lines.append("")

    if telem.get("fallback_events"):
        lines.append("> [!NOTE]")
        lines.append("> **Jev Provider Fallback:** " + " ".join(telem["fallback_events"]))
        lines.append("")

    # Console Warnings & Errors (Non-Blocking, Fixable)
    lines.append("---")
    lines.append("")
    lines.append("## Console Warnings & Errors (Non-Blocking, Fixable)")
    lines.append("")
    dedup_hyg: List[Dict[str, str]] = []
    seen_hyg = set()
    for s in results_doc["suites"]:
        for t in s["test_cases"]:
            for h in t.get("hygiene", []):
                key = (h["severity"], h["message"])
                if key not in seen_hyg:
                    seen_hyg.add(key)
                    dedup_hyg.append(h)

    if not dedup_hyg:
        lines.append("No fixable console warnings or errors observed.")
    else:
        lines.append("| Severity | TC / Route | Finding | Suggested Action |")
        lines.append("|---|---|---|---|")
        for h in dedup_hyg:
            msg_safe = h["message"].replace("|", "\\|")
            lines.append(f"| `{h['severity']}` | `{h['tc']}` (`{h['route']}`) | `{msg_safe}` | Inspect source read-only |")
    lines.append("")

    # Per-Suite Details
    for suite in results_doc["suites"]:
        lines.append("---")
        lines.append("")
        lines.append(f"## {suite['title']}")
        lines.append("")

        for tc in suite["test_cases"]:
            lines.append(f"### {tc['id']} — {tc['title']} — **{tc['status']}**")
            if tc["status"] == "PENDING_BROWSER":
                lines.append(f"- **Execution Mode**: `browser_only` — {tc.get('reason', 'Requires live /browser verification')}")
                lines.append("")
                continue

            if tc.get("account"):
                lines.append(f"- **Account / Role**: `{tc['account']}`")
            if tc["kind"] == "web":
                lines.append(f"- **Final URL**: `{tc.get('url', '-')}` ({tc['elapsed_ms']:.0f} ms)")
            else:
                api = tc["api"]
                lines.append(f"- **Endpoint**: `{api['method']} {api['url']}` → HTTP `{api['status_code']} {api['status_text']}` ({api['latency_ms']:.0f} ms)")
            if tc.get("description"):
                lines.append(f"- **Description**: {tc['description']}")
            if tc.get("captured"):
                cap_str = ", ".join(f"`{k}={v}`" for k, v in tc["captured"].items())
                lines.append(f"- **Captured Values**: {cap_str}")

            lines.append("- **Verified**:")
            for a in tc.get("deterministic_assertions", []):
                mark = "PASS" if a["verdict"] == "PASS" else "FAIL"
                lines.append(f"  - [{mark}] {a['label']} ({a['detail']})")
            for j in tc.get("jev_assertions", []):
                lines.append(f"  - [{j['verdict']}] *(Jev)* `{j['name']}`: {j['detail']}")
            for d in tc.get("db_checks", []):
                lines.append(f"  - [{d['verdict']}] *(DB)* {d['label']}: {d['detail']}")
            lines.append("")

            # API Markdown Exchange Block (if markdown or both mode)
            if tc["kind"] == "api" and api_evidence_mode in ("markdown", "both"):
                api = tc["api"]
                lines.append("| Method | Endpoint | Status | Latency |")
                lines.append("|---|---|---|---|")
                lines.append(f"| **`{api['method']}`** | `{api['url']}` | `{api['status_code']} {api['status_text']}` | `{api['latency_ms']:.0f} ms` |")
                lines.append("")
                if api.get("request_payload") is not None:
                    lines.append("**Request Payload:**")
                    lines.append("```json")
                    lines.append(format_json_pretty(api["request_payload"], max_chars=2500))
                    lines.append("```")
                    lines.append("")
                lines.append(f"**Response Result (`{api['status_code']} {api['status_text']}`):**")
                lines.append("```json")
                lines.append(format_json_pretty(api.get("response_body"), max_chars=2500))
                lines.append("```")
                lines.append("")

            if tc.get("screenshot"):
                lines.append(f"![{tc.get('screenshot_caption', tc['id'])}]({tc['screenshot']})")
                lines.append("")

    # Summary footer
    lines.append("---")
    lines.append("")
    lines.append(
        f"**Totals**: `{summary['pass']}` PASS · `{summary['fail']}` FAIL · "
        f"`{summary['uncertain']}` UNCERTAIN · `{summary['pending_browser']}` PENDING_BROWSER"
    )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main CLI Orchestration
# ---------------------------------------------------------------------------

def main() -> int:
    maybe_reexec_with_playwright_python()
    configure_playwright_env()

    parser = argparse.ArgumentParser(description="Execute e2e-jev.json with Playwright + Direct HTTP + Jev System One")
    parser.add_argument("plan_path", help="Path to e2e-jev.json")
    parser.add_argument("--headed", action="store_true", help="Launch visible Chromium instead of headless")
    parser.add_argument("--tc", help="Comma-separated TC IDs to run (e.g., TC-1A-1,TC-1B-1)")
    parser.add_argument("--suite", help="Comma-separated suite IDs to run")
    parser.add_argument("--provider", choices=["auto", "typesafe", "openrouter"], default="auto")
    parser.add_argument("--jev-url", help="Override Jev endpoint URL (e.g., local mock or proxy)")
    parser.add_argument("--api-evidence", choices=["card", "markdown", "both"], default="card")
    parser.add_argument("--skip-preflight", action="store_true", help="Skip preflight shell commands")
    parser.add_argument("--no-jev", action="store_true", help="Skip Jev API calls (deterministic assertions only)")
    parser.add_argument("--no-docx", action="store_true", help="Skip Word .docx generation")
    parser.add_argument("--dry-run", action="store_true", help="Validate plan and print execution plan without running")
    args = parser.parse_args()

    plan_path = expand_real_home(args.plan_path).resolve()
    if not plan_path.is_file():
        print(f"ERROR: plan not found: {plan_path}", file=sys.stderr)
        return 1

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    phase_dir = plan_path.parent
    screenshots_dir = phase_dir / "screenshots"

    tc_filter = set(x.strip() for x in args.tc.split(",") if x.strip()) if args.tc else None
    suite_filter = set(x.strip() for x in args.suite.split(",") if x.strip()) if args.suite else None

    jev_cfg = plan.get("jev", {})
    jev_client = JevClient(
        provider=args.provider,
        model_typesafe=str(jev_cfg.get("model_typesafe", "jev-latest")),
        model_openrouter=str(jev_cfg.get("model_openrouter", "typesafe/jev-1.14")),
        timeout_seconds=int(jev_cfg.get("timeout_seconds", 15)),
        custom_url=args.jev_url,
        enabled=not args.no_jev,
    )

    if args.dry_run:
        print(f"DRY RUN: {plan_path}")
        print(f"Base URL: {plan.get('meta', {}).get('base_url')}")
        print(f"Jev providers available: {jev_client.available_providers()}")
        for s in plan.get("suites", []):
            for tc in s.get("test_cases", []):
                print(f"  - [{tc['mode']}:{tc['kind']}] {tc['id']} — {tc['title']}")
        return 0

    run_t0 = time.perf_counter()
    variables = build_base_vars()
    preflight = plan.get("preflight", {})
    preflight_notes: List[str] = []

    # 1. Preflight commands & API token minting
    if not args.skip_preflight:
        for cmd_obj in preflight.get("commands", []):
            proc = subprocess.run(cmd_obj["cmd"], shell=True, capture_output=True, text=True, timeout=60)
            status_lbl = "OK" if proc.returncode == 0 else f"exit={proc.returncode}"
            preflight_notes.append(f"{cmd_obj.get('label', 'cmd')}: {status_lbl}")

        tok_cfg = preflight.get("token_command")
        if isinstance(tok_cfg, dict) and tok_cfg.get("cmd"):
            proc = subprocess.run(tok_cfg["cmd"], shell=True, capture_output=True, text=True, timeout=30)
            token_val = proc.stdout.strip().splitlines()[-1].strip() if proc.stdout.strip() else ""
            if token_val:
                var_name = str(tok_cfg.get("var", "API_TOKEN"))
                variables[var_name] = token_val
                preflight_notes.append(f"Minted {var_name}")
            else:
                preflight_notes.append(f"Token command empty (exit={proc.returncode})")

    # 2. Prepare upload fixture files
    upload_dir = Path(tempfile.mkdtemp(prefix="jev_e2e_uploads_"))
    for uf in preflight.get("upload_files", []):
        fname = str(uf["name"])
        if uf.get("type", "minimal_pdf") == "minimal_pdf":
            create_minimal_pdf(upload_dir / fname, label=fname)
        elif uf.get("content") is not None:
            (upload_dir / fname).write_text(str(uf["content"]), encoding="utf-8")

    # 3. Determine whether Playwright browser is needed
    needs_browser = False
    for s in plan.get("suites", []):
        if suite_filter and s["id"] not in suite_filter:
            continue
        for tc in s.get("test_cases", []):
            if tc_filter and tc["id"] not in tc_filter:
                continue
            if tc["mode"] == "jev":
                if tc["kind"] == "web" or (tc["kind"] == "api" and args.api_evidence in ("card", "both")):
                    needs_browser = True

    meta = plan.get("meta", {})
    base_url = str(meta["base_url"])
    viewport = meta.get("default_viewport") or {"width": 1440, "height": 900}
    accounts = preflight.get("accounts") or {}
    login_flow = preflight.get("login_flow") or {}
    session_cache: Dict[str, Any] = {}

    suite_results: List[Dict[str, Any]] = []
    tc_status_map: Dict[str, str] = {}

    pw_cm = None
    browser = None
    try:
        if needs_browser:
            from playwright.sync_api import sync_playwright
            pw_cm = sync_playwright().start()
            browser = launch_chromium_resilient(pw_cm, headless=not args.headed)

        for suite in plan.get("suites", []):
            if suite_filter and suite["id"] not in suite_filter:
                continue
            s_out = {"id": suite["id"], "title": suite["title"], "test_cases": []}
            for tc in suite.get("test_cases", []):
                if tc_filter and tc["id"] not in tc_filter:
                    continue

                if tc["mode"] == "browser_only":
                    res = {
                        "id": tc["id"],
                        "title": tc["title"],
                        "mode": "browser_only",
                        "kind": tc["kind"],
                        "status": "PENDING_BROWSER",
                        "reason": tc.get("reason", "Tagged browser_only"),
                        "hygiene": [],
                    }
                    s_out["test_cases"].append(res)
                    tc_status_map[tc["id"]] = "PENDING_BROWSER"
                    print(f"  [PENDING_BROWSER] {tc['id']} — {tc['title']}")
                    continue

                # Check depends_on
                deps = tc.get("depends_on") or []
                failed_dep = next((d for d in deps if tc_status_map.get(d) not in (None, "PASS")), None)
                if failed_dep:
                    res = {
                        "id": tc["id"],
                        "title": tc["title"],
                        "mode": "jev",
                        "kind": tc["kind"],
                        "status": "FAIL",
                        "elapsed_ms": 0.0,
                        "deterministic_assertions": [{"label": "Dependency", "verdict": "FAIL", "detail": f"Blocked by {failed_dep}"}],
                        "jev_assertions": [],
                        "db_checks": [],
                        "hygiene": [],
                    }
                    s_out["test_cases"].append(res)
                    tc_status_map[tc["id"]] = "FAIL"
                    print(f"  [FAIL] {tc['id']} — skipped (dependency {failed_dep} failed)")
                    continue

                if tc["kind"] == "api":
                    res = run_api_tc(
                        tc,
                        base_url=base_url,
                        variables=variables,
                        jev_client=jev_client,
                        jev_cfg=jev_cfg,
                        browser=browser,
                        screenshots_dir=screenshots_dir,
                        api_evidence_mode=args.api_evidence,
                    )
                else:
                    res = run_web_tc(
                        tc,
                        browser=browser,
                        base_url=base_url,
                        viewport=viewport,
                        accounts=accounts,
                        login_flow=login_flow,
                        session_cache=session_cache,
                        upload_dir=upload_dir,
                        variables=variables,
                        jev_client=jev_client,
                        jev_cfg=jev_cfg,
                        screenshots_dir=screenshots_dir,
                    )
                s_out["test_cases"].append(res)
                tc_status_map[tc["id"]] = res["status"]
                print(f"  [{res['status']}] {tc['id']} ({tc['kind']}, {res['elapsed_ms']:.0f}ms) — {tc['title']}")

            if s_out["test_cases"]:
                suite_results.append(s_out)
    finally:
        if browser is not None:
            browser.close()
        if pw_cm is not None:
            pw_cm.stop()
        shutil.rmtree(upload_dir, ignore_errors=True)

    all_tcs = [t for s in suite_results for t in s["test_cases"]]
    summary = {
        "total": len(all_tcs),
        "pass": sum(1 for t in all_tcs if t["status"] == "PASS"),
        "fail": sum(1 for t in all_tcs if t["status"] == "FAIL"),
        "uncertain": sum(1 for t in all_tcs if t["status"] == "UNCERTAIN"),
        "pending_browser": sum(1 for t in all_tcs if t["status"] == "PENDING_BROWSER"),
    }
    escalations = {
        "failed": [t["id"] for t in all_tcs if t["status"] == "FAIL"],
        "uncertain": [t["id"] for t in all_tcs if t["status"] == "UNCERTAIN"],
        "pending_browser": [t["id"] for t in all_tcs if t["status"] == "PENDING_BROWSER"],
    }

    results_doc = {
        "schema_version": "1.0",
        "plan_path": str(plan_path),
        "executed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "total_elapsed_seconds": round(time.perf_counter() - run_t0, 2),
        "api_evidence_mode": args.api_evidence,
        "preflight_notes": preflight_notes,
        "telemetry": jev_client.telemetry(),
        "summary": summary,
        "escalations": escalations,
        "suites": suite_results,
    }

    results_path = phase_dir / "jev-results.json"
    results_path.write_text(json.dumps(results_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    report_md_path = phase_dir / "e2e-qa-report.md"
    report_md_path.write_text(generate_markdown_report(plan, results_doc, args.api_evidence), encoding="utf-8")

    docx_msg = "skipped (--no-docx)"
    if not args.no_docx:
        md_to_docx = Path(__file__).resolve().parent / "md_to_docx.py"
        if not md_to_docx.is_file():
            md_to_docx = get_real_home() / ".dotfiles/agents-skills/skills/e2e-checklist/scripts/md_to_docx.py"
        report_docx_path = phase_dir / "e2e-qa-report.docx"
        proc = subprocess.run(
            [sys.executable, str(md_to_docx), str(report_md_path), str(report_docx_path)],
            capture_output=True,
            text=True,
        )
        docx_msg = proc.stdout.strip() or proc.stderr.strip()

    print(
        f"\nDONE in {results_doc['total_elapsed_seconds']:.2f}s — "
        f"PASS={summary['pass']} FAIL={summary['fail']} "
        f"UNCERTAIN={summary['uncertain']} PENDING_BROWSER={summary['pending_browser']}"
    )
    print(f"Results: {results_path}")
    print(f"Report:  {report_md_path}")
    print(f"Docx:    {docx_msg}")
    return 1 if summary["fail"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
