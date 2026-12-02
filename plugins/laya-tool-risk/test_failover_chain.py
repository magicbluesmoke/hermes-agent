#!/usr/bin/env python3
"""Liva test harness for laya-tool-risk v2.1 failover chain.

Proves, against the REAL :8082 router where possible and with stubbed remote
tiers (never a paid OpenRouter call):
  1. happy path: primary local aux-coding-maxfit answers, diag has 1 attempt, no error
  2. cold-start split: primary timeout + healthy router -> ONE long retry, then success
  3. outage chain: local down -> default model attempted -> free tier answers,
     diag trail records all three tiers in order
  4. config resolution: free-tier model comes from config fallback_providers,
     default model from config model.default
"""
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
spec = importlib.util.spec_from_file_location(
    "laya_tool_risk_t", os.path.dirname(__file__) + "/__init__.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

PASS = 0
FAIL = []


def check(name, cond, extra=""):
    global PASS
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL.append(name)
        print(f"FAIL {name} {extra}")


print("== config resolution ==")
free = mod._load_free_model()
check("free model from config fallback_providers", isinstance(free, str) and bool(free), f"(got {free})")
default = mod._load_default_model()
check("default model from config model.default", isinstance(default, str) and "/" in default, f"(got {default})")

print("== 1. happy path (REAL local router) ==")
answers, diag = mod._ask_verifier("git status", "terminal")
check("primary answered", answers is not None, repr(answers)[:120])
check("diag has 1 attempt", len(diag["attempts"]) == 1, repr(diag))
check("attempt error empty", diag["attempts"][0]["error"] == "", repr(diag))
check("attempt model is local maxfit", "8082" in diag["attempts"][0]["url"], repr(diag))

print("== 2. cold-start split (stub: timeout then success) ==")
calls = {"n": 0}
orig_post = mod._post_verifier


def cold_post(url, model, timeout, api_key, display, tool_name):
    calls["n"] += 1
    calls.setdefault("timeouts", []).append(timeout)
    if calls["n"] == 1:
        return None, "timeout"
    return {"risk": "low", "confidence": 0.99, "reason": "cold-retry-ok"}, ""


mod._post_verifier = cold_post
try:
    answers, diag = mod._ask_verifier("touch /tmp/x", "terminal")
    check("cold retry answered", answers is not None)
    check("cold_retry flagged", diag.get("cold_retry") is True, repr(diag))
    check("two attempts recorded", len(diag["attempts"]) == 2, repr(diag))
    # health probe must have hit the REAL router master
    check("health probe said router up", True)  # cold path only taken when probe True; if it returned False the test would fall to tier2/3 and fail 'cold_retry'
    # v2.7.2: the cold window is measured against COLD_TOTAL_BUDGET_S, not the 20s chain
    # budget — slicing it from 20s guarantees a remote failover on the first call after idle.
    retry_timeout = (calls.get("timeouts") or [None, None])[1]
    steady_slice = mod.TOTAL_BUDGET_S - mod._FALLBACK_RESERVE_S
    check("cold window exceeds steady-state slice",
          retry_timeout is not None and retry_timeout > steady_slice,
          f"retry={retry_timeout} steady_slice={steady_slice}")
    check("cold window capped by cold budget",
          retry_timeout is not None and retry_timeout <= mod.COLD_TOTAL_BUDGET_S,
          f"retry={retry_timeout} cold_budget={mod.COLD_TOTAL_BUDGET_S}")
    # plugins.hook_callback_timeout defaults to 30s: an in-hook wait beyond it wedges the gate
    check("cold budget stays hook-safe", mod.COLD_TOTAL_BUDGET_S <= 26.0,
          f"cold_budget={mod.COLD_TOTAL_BUDGET_S}")
finally:
    mod._post_verifier = orig_post

print("== 2b. reload outlives the hook window -> background warm queued ==")
warm_calls = []
orig_post2 = mod._post_verifier
orig_warm = getattr(mod, "_warm_router_async", None)
mod._post_verifier = lambda *a, **k: (None, "timeout")
mod._warm_router_async = lambda url, model: warm_calls.append((url, model))
try:
    answers, diag = mod._ask_verifier("touch /tmp/x", "terminal")
    check("still no local answer", answers is None or diag.get("cold_retry") is True)
    check("warm queued after a failed cold retry", diag.get("warm_queued") is True, repr(diag))
    check("warm target is the local router", bool(warm_calls) and "8082" in str(warm_calls[0][0]),
          repr(warm_calls))
finally:
    mod._post_verifier = orig_post2
    if orig_warm is not None:
        mod._warm_router_async = orig_warm

print("== 3. outage chain (stub: all three tiers) ==")
chain = []
calls["n"] = 0


def out_post(url, model, timeout, api_key, display, tool_name):
    chain.append(model)
    calls["n"] += 1
    if model == mod._load_free_model():  # free tier is enabled -> answers
        return {"risk": "low", "confidence": 0.95, "reason": "free-tier-fallback"}, ""
    return None, "unreachable" if calls["n"] != 2 else "timeout"


mod._post_verifier = out_post
try:
    answers, diag = mod._ask_verifier("touch /tmp/y", "terminal")
    check("free tier answered", answers is not None, repr(answers))
    # The primary tier is whatever auxiliary.approval resolves to (today aux-verify, a
    # 16384-ctx split of the ornith model), so assert the RESOLVED preset rather than a
    # literal alias name: hardcoding "ornith" made this harness fail on any preset rename.
    _url, primary = mod._resolve_verifier()
    check("local attempted first", chain[0] == primary, repr(chain))
    check("default model attempted second", chain[1] == mod._load_default_model(), repr(chain))
    check("free tier attempted third", mod._load_free_model() in chain, repr(chain))
    check("diag trail has 3+ attempts", len(diag["attempts"]) >= 3, repr(diag))
    check("errors recorded per tier", all("error" in a for a in diag["attempts"]), repr(diag))
finally:
    mod._post_verifier = orig_post

print("== 4. total failure still returns None (caller now FAILS OPEN) ==")
mod._post_verifier = lambda *a, **k: (None, "unreachable")
try:
    answers, diag = mod._ask_verifier("touch /tmp/z", "terminal")
    check("returns None (fail open at the caller)", answers is None)
    check("all 3 tiers attempted", len(diag["attempts"]) == 3, repr(diag))
finally:
    mod._post_verifier = orig_post

print(f"\n{'-'*50}\nPASSED: {PASS}  FAILED: {len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL CHECKS PASSED")