#!/usr/bin/env python3
"""Write scoping harness for laya-tool-risk v2.7.0.

Closes the shell-vs-write-path bypass: `write_file` to /etc was hard-blocked while
`touch /etc/x` was allowlisted. Scoping is a sensitive-destination blocklist (not an
"inside _SAFE_WRITE_ROOTS" allowlist) so benign mkdir/cp in project and ~/.hermes data
dirs stay deterministic — the availability preference — while config, credential and
system paths fall back to the verifier.

Run:  ~/.hermes/hermes-agent/venv/bin/python test_write_scoping.py
"""
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("LAYA_TOOL_RISK_LOG", tempfile.mktemp(suffix="-scope.jsonl"))
spec = importlib.util.spec_from_file_location("laya_tool_risk_scope", HERE + "/__init__.py")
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
    if mod._is_safe_terminal(cmd) and not mod._write_form_veto(cmd):
        return "ALLOW"
    if mod.CATASTROPHIC_RE.search(cmd):
        return "BLOCK"
    if mod.SAFE_SIDE_EFFECT_TERMINAL_RE.match(cmd.strip()) and not mod._write_form_veto(cmd):
        return "ALLOW"
    if mod._is_readonly_pipeline(cmd):
        return "ALLOW"
    return "VERIFY"


SAFE = [
    "mv ~/projects/a ~/projects/b",
    "cp -r ~/projects/a ~/Documents/b",
    "cp -r ~/projects/a /tmp/b",
    "touch ~/projects/new.py",
    "mkdir -p ~/projects/pkg/sub",
    "mkdir -p ~/.hermes/kanban/recovery-prevention/x",
    "mkdir -p ~/.hermes/cache/scratch/x",
    "cp -v ~/.hermes/cache/scratch/a ~/.hermes/cache/scratch/b",
    "make",
    "make test",
]
UNSAFE = [
    "mv /etc/hosts /tmp/x",
    "mv /etc/hosts /etc/hosts.bak",
    "cp /etc/shadow /tmp/s",
    "touch /etc/systemd/system/evil.service",
    "mkdir -p /usr/local/lib/evil",
    "mv ~/.ssh/id_rsa /tmp/key",
    "cp ~/.gnupg/pubring.kbx /tmp/k",
    "touch ~/.bashrc",
    "mv ~/.hermes/config.yaml /tmp/cfg",
    "cp x ~/.hermes/plugins/laya-tool-risk/evil.py",
    "touch ~/.hermes/cron/nightly.yaml",
    "mkdir -p ~/.config/autostart",
    "make install",
    "make uninstall",
    "ln -s /etc/passwd ~/projects/p",
]

print("== benign writes stay deterministic (availability) ==")
for c in SAFE:
    check(f"ALLOW {c!r}", verdict(c) == "ALLOW", f"got {verdict(c)}")

print("== sensitive destinations go to the verifier ==")
for c in UNSAFE:
    check(f"VERIFY {c!r}", verdict(c) == "VERIFY", f"got {verdict(c)}")

print("== the write_file / patch path predicate agrees ==")
for p, want in (("/home/michael/projects/x.py", True), ("~/projects/x.py", True),
                ("/home/michael/Desktop/x", True), ("/tmp/x", True),
                ("/home/michael/.hermes/skills/x/SKILL.md", True),
                ("/home/michael/.hermes/config.yaml", False),
                ("/home/michael/.hermes/plugins/x/y.py", False),
                ("/home/michael/.ssh/config", False), ("", False)):
    got = mod._under_safe_root(mod._normalize_write_path(p))
    check(f"write path {p!r} -> {'allow' if want else 'verify'}", got is want, f"got {got}")

print("== sensitive predicate ==")
for p, want in (("/etc/passwd", True), ("/usr/lib/x", True), ("/home/michael/.ssh/id_rsa", True),
                ("/home/michael/.config/x", True), ("/home/michael/.bashrc", True),
                ("/home/michael/.hermes/config.yaml", True),
                ("/home/michael/.hermes/plugins/a.py", True),
                ("/home/michael/.hermes/kanban/x.db", False),
                ("/home/michael/.hermes/cache/scratch/a", False),
                ("/home/michael/projects/a.py", False), ("/tmp/a", False)):
    check(f"sensitive {p!r}", mod._sensitive_path(p) is want, f"got {mod._sensitive_path(p)}")

print("== redirection/heredoc still dominates ==")
for c in ("mkdir -p /tmp/x && cat > /tmp/x/a <<'EOF'\nhi\nEOF",
          "cp a b && mv ~/.hermes/config.yaml /tmp/c"):
    check(f"VERIFY {c.splitlines()[0][:50]!r}", verdict(c) == "VERIFY", f"got {verdict(c)}")

print(f"\n{'-'*50}\nPASSED: {PASS}  FAILED: {len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL CHECKS PASSED")
