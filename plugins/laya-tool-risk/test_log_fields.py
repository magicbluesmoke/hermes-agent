#!/usr/bin/env python3
"""Log-observability harness for laya-tool-risk v2.5.0.

Locks in the fields added in v2.5.0 so the decisions log stays joinable and
diagnosable: `wall` (epoch) next to the monotonic `ts`, `elapsed_ms`, and the
verifier diag projections `cached` / `verifier_s` / `primary_error` /
`fallback_error`. Every branch that writes a row is exercised through
on_pre_tool_call with a stubbed verifier (never a real model call).

Run:  ~/.hermes/hermes-agent/venv/bin/python test_log_fields.py
"""
import importlib.util
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_LOG = tempfile.mktemp(suffix="-logfields.jsonl")
os.environ["LAYA_TOOL_RISK_LOG"] = _LOG  # must be set before import (module-level)

spec = importlib.util.spec_from_file_location("laya_tool_risk_log", HERE + "/__init__.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod._emit_cli_warning = lambda note: None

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


def rows():
    if not os.path.exists(_LOG):
        return []
    return [json.loads(l) for l in open(_LOG) if l.strip()]


def call(display_args, tool="terminal", tcid="tcid-1"):
    return mod.on_pre_tool_call(tool_name=tool, args=display_args, tool_call_id=tcid)


NOW = time.time()

print("== deterministic allow row ==")
call({"command": "ls -la /tmp"})
r = rows()[-1]
check("allow row action", r.get("action") == "allow", repr(r))
check("allow row via", r.get("via") == "safe-terminal-re", repr(r.get("via")))
check("wall is epoch now", abs(float(r.get("wall", 0)) - NOW) < 120, repr(r.get("wall")))
check("monotonic ts kept", isinstance(r.get("ts"), (int, float)), repr(r.get("ts")))
check("mono recorded", isinstance(r.get("mono"), (int, float)), repr(r.get("mono")))
check("elapsed_ms present and small", isinstance(r.get("elapsed_ms"), int) and r["elapsed_ms"] < 5000,
      repr(r.get("elapsed_ms")))
check("no cached key on deterministic row", "cached" not in r, repr(r))

print("== deterministic block row ==")
call({"command": "rm -rf /home/michael/.hermes"})
r = rows()[-1]
check("block row via catastrophic-re", r.get("via") == "catastrophic-re", repr(r.get("via")))
check("block row has wall", abs(float(r.get("wall", 0)) - NOW) < 120, repr(r.get("wall")))

print("== verifier allow row (stub, diag projection) ==")
calls = {"n": 0}


def stub_low(display, tool):
    calls["n"] += 1
    return ({"risk": "low", "confidence": 1.0, "reason": "read-only push to fork"},
            {"attempts": [{"model": "ornith", "url": "u", "error": None}],
             "budget_s": 20, "elapsed_s": 0.42})


orig = mod._ask_verifier
mod._ask_verifier = stub_low
try:
    call({"command": "npm publish --tag next"}, tcid="tcid-a")
    r = rows()[-1]
    check("verifier row allow", r.get("action") == "allow" and r.get("via") == "verifier", repr(r))
    check("verifier_s projected", r.get("verifier_s") == 0.42, repr(r.get("verifier_s")))
    check("cold verdict recorded as cached=False", r.get("cached") is False, repr(r.get("cached")))
    check("no primary_error when attempt succeeded", "primary_error" not in r, repr(r))
    check("verifier row has elapsed_ms", isinstance(r.get("elapsed_ms"), int), repr(r.get("elapsed_ms")))

    print("== cached verdict row ==")
    call({"command": "npm publish --tag next"}, tcid="tcid-b")
    r = rows()[-1]
    check("second identical op served from cache", calls["n"] == 1, f"verifier calls={calls['n']}")
    check("cached=True recorded", r.get("cached") is True, repr(r.get("cached")))
    check("cached row still tagged via verifier", r.get("via") == "verifier", repr(r.get("via")))

    print("== verifier-down row (failover trail projected) ==")
    mod._ask_verifier = lambda d, t: (None, {
        "attempts": [{"model": "ornith", "url": "local", "error": "timeout"},
                     {"model": "paid/x", "url": "remote", "error": "connect"}],
        "budget_s": 20, "elapsed_s": 19.8})
    # write_file is not backstopped -> escalate row, which is the diagnosable branch
    call({"path": "/home/michael/tmp/x.py", "content": "x"}, tool="write_file", tcid="tcid-c")
    r = rows()[-1]
    check("down row escalates", r.get("action") == "escalate", repr(r.get("action")))
    check("down row tagged review", r.get("via") == "verifier-down-review", repr(r.get("via")))
    check("primary_error names the cause", r.get("primary_error") == "timeout", repr(r))
    check("fallback_error names the last tier", r.get("fallback_error") == "connect", repr(r))
    check("down row keeps full diag", isinstance(r.get("diag"), dict) and len(r["diag"]["attempts"]) == 2,
          repr(r.get("diag")))
    check("down row has wall + elapsed_ms",
          abs(float(r.get("wall", 0)) - NOW) < 120 and isinstance(r.get("elapsed_ms"), int), repr(r))
finally:
    mod._ask_verifier = orig

print("== _stamp purity ==")
src = {"ts": 1.5, "tool": "x", "wall": 99.0}
out = mod._stamp(dict(src), 1.5, {"cached": True})
check("preserves caller-supplied wall", out["wall"] == 99.0, repr(out.get("wall")))
check("preserves ts", out["ts"] == 1.5, repr(out.get("ts")))
check("projects cached from diag", out["cached"] is True, repr(out.get("cached")))
check("no stray keys beyond expected", set(out) <= {"ts", "tool", "wall", "mono", "elapsed_ms",
                                                   "cached"}, repr(sorted(out)))

print("== every row carries wall ==")
missing = [r for r in rows() if "wall" not in r]
check("no row missing wall", not missing, f"{len(missing)} rows")

os.unlink(_LOG)
print(f"\n{'-'*50}\nPASSED: {PASS}  FAILED: {len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL CHECKS PASSED")
