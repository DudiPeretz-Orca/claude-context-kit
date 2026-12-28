#!/usr/bin/env bash
# SessionStart hook: announce the per-session rules file; after compaction,
# re-inject its contents. Never fails: any error prints nothing and exits 0.
set -u
trap 'exit 0' ERR EXIT

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)" || exit 0

python3 -I -c '
import importlib.util, json, os, sys
spec = importlib.util.spec_from_file_location("rules_path", os.path.join(sys.argv[1], "rules_path.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

CAP = 8000
obj = mod.load_stdin()
path = mod.rules_path(obj, os.environ, os.getcwd())
ctx = ("Session rules file: %s. When the user sets a rule, constraint or decision "
       "for this session, append it there as a bullet. Use this exact absolute path, "
       "also when working in a worktree or another directory." % path)
if obj.get("source") == "compact":
    head = ctx + "\nRules agreed earlier in this session (re-injected after compaction):\n"
    rules = mod.collect_rules(path, CAP - len(head.encode()))
    if rules:
        ctx = head + rules
print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}}))
' "$here" 2>/dev/null || true
exit 0
