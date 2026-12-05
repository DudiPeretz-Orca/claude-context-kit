#!/usr/bin/env bash
# PreCompact hook: stdout becomes instructions for the compaction summary.
# Never fails (exit 2 would block compaction): any error prints nothing, exit 0.
set -u
trap 'exit 0' ERR EXIT

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd)" || exit 0

python3 -I -c '
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("rules_path", os.path.join(sys.argv[1], "rules_path.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
rules_path, load_stdin = mod.rules_path, mod.load_stdin

path = rules_path(load_stdin(), os.environ, os.getcwd())
print("When writing the compaction summary:")
print("- Keep verbatim every rule, constraint and decision the user stated.")
print("- Keep open tasks, next steps and the files being edited.")
print("- Drop raw tool output; keep only its conclusions.")
print("- The session rules file is at %s; mention that it exists and should be re-read." % path)
' "$here" 2>/dev/null || true
exit 0
