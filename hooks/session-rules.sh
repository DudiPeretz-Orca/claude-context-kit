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
rules_path, load_stdin = mod.rules_path, mod.load_stdin

CAP = 8000
obj = load_stdin()
path = rules_path(obj, os.environ, os.getcwd())
source = obj.get("source")
ctx = ("Session rules file: %s. When the user sets a rule, constraint or decision "
       "for this session, append it there as a bullet." % path)
if source == "compact":
    try:
        with open(path, "rb") as f:
            data = f.read(CAP + 1).decode("utf-8", "replace")
    except OSError:
        data = ""
    if data.strip():
        head = ctx + "\nRules agreed earlier in this session (re-injected after compaction):\n"
        if len((head + data).encode()) > CAP:
            tail = "\n[truncated: full file at %s]" % path
            room = CAP - len((head + tail).encode())
            data = data.encode()[:max(room, 0)].decode("utf-8", "ignore").rstrip("\n") + tail
        ctx = head + data
print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}}))
' "$here" 2>/dev/null || true
exit 0
