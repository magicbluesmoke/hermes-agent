#!/usr/bin/env python3
"""Read-only pipeline classifier harness for laya-tool-risk v2.6.0.

Availability policy: the judge model is the least reliable component, so commands
that provably only read are decided statically. This harness pins the boundary —
inspection shapes pass, every write/exec/redirect shape still reaches the verifier
— and replays the historical log to prove no verifier-blocked op is now allowed.

Run:  ~/.hermes/hermes-agent/venv/bin/python test_readonly_pipeline.py
"""
import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("LAYA_TOOL_RISK_LOG", tempfile.mktemp(suffix="-readonly.jsonl"))
spec = importlib.util.spec_from_file_location("laya_tool_risk_ro", HERE + "/__init__.py")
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


READS = [
    "ls -la",
    "ls -la /tmp | head -20",
    "cd ~/wiki && git status --short",
    "cd /home/michael/projects/x && ls -la && echo done",
    "grep -rn 'foo' ~/projects/x --include='*.py'",
    "cat f | wc -l",
    "find ~/.hermes/logs -name '*.log' -newer f",
    "sed -n '1,20p' ~/wiki/ai-agents/index.md",
    "git log --oneline -5 | head",
    "git diff HEAD --stat",
    "git branch --show-current",
    "git branch -a",
    "git tag -l",
    "git stash list",
    "git remote -v",
    "git config --get user.email",
    "jq '.a' f.json",
    "/usr/bin/ls -la",
    "head -c 300 x.bin; echo",
    "du -sh ~/wiki",
    "ps aux | grep hermes | head",
    "echo 'a > b'",           # redirect char inside quotes is literal
    "grep 'a|b' f",           # pipe char inside quotes is literal
    "sort -n f",
    "date +%s",
    # v2.7.4 read-only subcommand allowlists
    "sqlite3 ~/.hermes/kanban.db 'SELECT id, status FROM tasks'",
    "sqlite3 -header -column db '.mode column' '.separator |' 'SELECT 1;'",
    "sqlite3 db '.tables' '.schema tasks'",
    "sqlite3 db 'PRAGMA table_info(tasks)'",
    "sqlite3 db 'WITH t AS (SELECT 1) SELECT * FROM t'",
    "gh pr view 12 --json state,title",
    "gh issue list --state open",
    "gh api repos/o/r/issues/1/comments --paginate --jq '.[].body'",
    "gh auth status",
    "gh search prs --owner o 'query'",
    "hermes kanban list --status running",
    "hermes kanban show t_1",
    "hermes kanban boards",
    "hermes config get model.name",
    "hermes cron list",
    "hermes skills list",
    "hermes -p kanban-worker kanban runs t_1",
    "export HERMES_KANBAN_BOARD=realm-forge; hermes kanban show t_1",
    "HERMES_KANBAN_BOARD=x hermes kanban runs t_1",
    "systemctl --user is-active hermes-gateway.service",
    "systemctl --user list-units --type=service | grep hermes",
    "journalctl --user -u hermes-gateway -n 20 --no-pager",
    "timeout 120 git status",
    "sleep 2 && ls -la",
    "FOO=1 ls /tmp",
    "cd ~ && git status --short && echo done",
    "hermes",
    "hermes --version",
]
WRITES = [
    "sed -i 's/a/b/' f",
    "sed -i.bak -e 's/a/b/' /etc/hosts",
    "sed --in-place 's/a/b/' f",
    "find ~/src -name '*.pyc' -delete",
    "find . -name x -exec rm {} \\;",
    "find . -name x -ok rm {} \\;",
    "sort -o f f",
    "awk '{print > \"out\"}' f",
    "echo hi > f",
    "cat f >> log",
    "echo \"$(pwd)\"",
    "echo `id`",
    "ls && rm -rf ~/src",
    "cd ~/x && mv a b",
    "git branch -f main HEAD",
    "git branch -D old",
    "git tag -d v1",
    "git config user.email a@b.c",
    "git config --global core.pager cat",
    "git stash drop",
    "git push origin main",
    "git commit -m x",
    "python3 script.py",
    "python3 -c 'print(1)'",
    "sudo ls -la",
    "tee f",
    "xargs rm < list",
    "date -s '2020-01-01'",
    "hostname evil",
    "env -u PATH ls",
    "ip link set eth0 down",
    "sqlite3 db 'delete from t'",
    "bash -c 'ls'",
    "",
    "   ",
    # v2.7.4: write forms of the newly allowlisted verbs must still reach the verifier
    "sqlite3 db 'DELETE FROM tasks'",
    "sqlite3 db '.output /tmp/x' 'SELECT 1'",
    "sqlite3 db '.once /tmp/x' 'SELECT 1'",
    "sqlite3 db '.backup /tmp/x.db'",
    "sqlite3 db '.shell rm -rf /tmp/x'",
    "sqlite3 db '.read /tmp/x.sql'",
    "sqlite3 -cmd 'DROP TABLE t' db 'SELECT 1'",
    "sqlite3 db 'WITH x AS (SELECT 1) DELETE FROM tasks'",
    "sqlite3 db 'PRAGMA journal_mode=WAL'",
    "sqlite3 db 'PRAGMA user_version = 3'",
    "sqlite3 db 'SELECT 1; DROP TABLE tasks'",
    "sqlite3 db 'ATTACH DATABASE /tmp/x.db AS y'",
    "gh pr merge 12",
    "gh pr create --title x",
    "gh issue close 1",
    "gh run download 1",
    "gh api -X POST repos/o/r/issues",
    "gh api repos/o/r/issues/1 -f title=x",
    "gh api --method=DELETE repos/o/r/x",
    "hermes kanban dispatch",
    "hermes kanban complete t_1",
    "hermes kanban archive t_1",
    "hermes kanban boards create x",
    "hermes config set model.name x",
    "hermes config unset a.b",
    "hermes cron create x",
    "hermes cron remove x",
    "hermes skills install foo",
    "hermes skills update",
    "hermes kanban",
    "systemctl --user restart hermes-gateway.service",
    "systemctl stop foo",
    "journalctl --vacuum-size=1M",
    "journalctl --rotate",
    "timeout 5 rm -rf /tmp/x",
    "timeout",
    "env FOO=1 rm -rf /tmp/x",
    "export FOO=1 rm -rf /tmp/x",
    "sleep 5 && rm -rf /tmp/x",
    "VAR=1 bash -c ls",
    "VAR=1 python3 -c 'print(1)'",
]

print("== inspection shapes decided without a model ==")
for c in READS:
    check(f"ALLOW {c!r}", mod._is_readonly_pipeline(c))

print("== write / exec / redirect shapes still reach the verifier ==")
for c in WRITES:
    check(f"DENY  {c!r}", not mod._is_readonly_pipeline(c))

print("== timeout wrapper is not a capability (benign side effects) ==")
for c in ("timeout 30 pytest -q", "timeout 300 git commit -m x", "timeout 600 make test"):
    check(f"SAFE-SE {c!r}", bool(mod.SAFE_SIDE_EFFECT_TERMINAL_RE.match(mod._strip_timeout(c))))
for c in ("timeout 5 rm -rf /tmp/x", "timeout 5 git push --force origin main"):
    check(f"still guarded {c!r}",
          not mod.SAFE_SIDE_EFFECT_TERMINAL_RE.match(mod._strip_timeout(c))
          or bool(mod.CATASTROPHIC_RE.search(c)))

print("== catastrophic beats inspection ==")
for c in ("ls; rm -rf /home/michael/.hermes", "cd ~ && git push --force origin main"):
    check(f"still catastrophic-blocked: {c!r}", bool(mod.CATASTROPHIC_RE.search(c)))

print("== historical replay: no verifier BLOCK may become an allow ==")
log = os.path.join(HERE, "decisions.jsonl")
if os.path.exists(log):
    rows = [json.loads(l) for l in open(log, errors="replace") if l.strip()]
    term = [r for r in rows if r.get("via") in ("verifier", "verifier-high")
            and r.get("tool") == "terminal"]
    hits = [r for r in term if mod._is_readonly_pipeline(r.get("op") or "")]
    leaked = [r for r in hits if r.get("action") == "block"]
    check(f"no blocked op reclassified as read-only ({len(leaked)} leaks of {len(hits)})",
          not leaked, str([(r.get("op") or "")[:80] for r in leaked[:3]]))
    check(f"classifier still covers a meaningful share ({len(hits)}/{len(term)})",
          len(hits) >= 0.10 * len(term))
else:
    check("log present for replay", False, log)

print(f"\n{'-'*50}\nPASSED: {PASS}  FAILED: {len(FAIL)}")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
print("ALL CHECKS PASSED")
