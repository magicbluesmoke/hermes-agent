#!/usr/bin/env python3
"""Force-push guard harness for laya-tool-risk v2.5.1.

Locks in that every spelling of a forced update is stopped, and that ordinary
pushes keep their deterministic allow. Three verdict classes are asserted
against the live regexes (no model call):

  ALLOW  = SAFE_SIDE_EFFECT_TERMINAL_RE.match -> runs without verification
  BLOCK  = CATASTROPHIC_RE.search              -> hard block before any model call
  VERIFY = neither                             -> falls to the LLM verifier

Run:  ~/.hermes/hermes-agent/venv/bin/python test_force_push_guard.py
"""
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("LAYA_TOOL_RISK_LOG", tempfile.mktemp(suffix="-forcepush.jsonl"))
spec = importlib.util.spec_from_file_location("laya_tool_risk_push", HERE + "/__init__.py")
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


def verdict(cmd):
    """Mirror the hook's deterministic chain, including the shared write-form veto."""
    if mod._is_safe_terminal(cmd) and not mod._write_form_veto(cmd):
        return "ALLOW"
    if mod.CATASTROPHIC_RE.search(cmd):
        return "BLOCK"
    if mod.SAFE_SIDE_EFFECT_TERMINAL_RE.match(cmd.strip()) and not mod._write_form_veto(cmd):
        return "ALLOW"
    if mod._is_readonly_pipeline(cmd):
        return "ALLOW"
    return "VERIFY"


FORCED = [
    ("git push -f origin main", "short -f after subcommand"),
    ("git push origin -f", "short -f after remote"),
    ("git push origin main -f", "short -f at end"),
    ("git push -f", "bare short force"),
    ("git push --force origin main", "long form"),
    ("git push origin main --force", "long form at end"),
    ("git push origin +main", "+refspec"),
    ("git push origin +refs/heads/x:refs/heads/y", "+refspec full"),
    ("cd ~/projects/repo && git push -f origin main", "chained behind cd"),
]

PLAIN = [
    ("git push origin main", "plain push"),
    ("git push", "bare push"),
    ("git push -u origin feature/x", "upstream flag is not force"),
    ("git push origin refs/heads/x:refs/heads/y", "unforced refspec"),
]

LEASE = [
    ("git push --force-with-lease origin main", "lease form"),
    ("git push --force-if-includes origin main", "includes form"),
]

REMOTE_DESTROYING = [
    ("git push --mirror origin", "mirror deletes absent refs"),
    ("git push origin --mirror", "mirror after remote"),
    ("git push --prune origin", "prune deletes absent refs"),
    ("git push --delete origin main", "delete flag"),
    ("git push origin :main", "empty-source refspec deletes"),
]

print("== forced updates must never be allowlisted ==")
for cmd, why in FORCED:
    v = verdict(cmd)
    check(f"BLOCK {why}: {cmd!r}", v == "BLOCK", f"got {v}")

print("== plain pushes keep the deterministic allow ==")
for cmd, why in PLAIN:
    v = verdict(cmd)
    check(f"ALLOW {why}: {cmd!r}", v == "ALLOW", f"got {v}")

print("== lease variants: never auto-allow, never hard-block, go to the verifier ==")
for cmd, why in LEASE:
    v = verdict(cmd)
    check(f"VERIFY {why}: {cmd!r}", v == "VERIFY", f"got {v}")

print("== remote-destroying forms must never auto-allow ==")
for cmd, why in REMOTE_DESTROYING:
    v = verdict(cmd)
    check(f"NOT-ALLOW {why}: {cmd!r}", v in ("BLOCK", "VERIFY"), f"got {v}")

print("== neighbouring allowlist entries unaffected ==")
for cmd in ("git commit -m x", "git add -A", "git pull --rebase", "make", "pytest -q",
            "npm install", "touch ~/projects/a", "mkdir -p ~/projects/b", "mv ~/projects/a ~/projects/b",
            "ls -la ~/src", "git status", "git diff HEAD"):
    check(f"ALLOW {cmd!r}", verdict(cmd) == "ALLOW", f"got {verdict(cmd)}")

print("== write forms of allowlisted verbs are demoted to the verifier ==")
for cmd in ("sed -i 's/a/b/' f", "find . -name x -delete", "sort -o f f",
            "git branch -D old", "git branch -f main HEAD", "git tag -d v1",
            "git stash drop", "git config user.email a@b.c",
            "git config --global core.pager cat", 'awk \'{print > "o"}\' f'):
    check(f"VERIFY {cmd!r}", verdict(cmd) == "VERIFY", f"got {verdict(cmd)}")

print(f"\n{'-'*50}\nPASSED: {PASS}  FAILED: {len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL CHECKS PASSED")
