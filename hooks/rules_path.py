"""Single source of truth for the per-session rules file path.

Library: rules_path(stdin_obj, env, pwd) -> Path
CLI:     python3 -I rules_path.py  (hook JSON on stdin, prints the path)
"""
import json
import re
import sys
from pathlib import Path


def sanitize(session_id):
    sid = session_id if isinstance(session_id, str) else ""
    return re.sub(r"[^A-Za-z0-9_-]", "", sid)[:128] or "default"


def rules_path(stdin_obj, env, pwd):
    obj = stdin_obj if isinstance(stdin_obj, dict) else {}
    cwd = obj.get("cwd")
    project = env.get("CLAUDE_PROJECT_DIR") or (cwd if isinstance(cwd, str) and cwd else "") or pwd
    return Path(project) / ".context-kit" / "session-rules" / (sanitize(obj.get("session_id")) + ".md")


def load_stdin():
    try:
        obj = json.loads(sys.stdin.read())
    except Exception:
        return {}
    return obj if isinstance(obj, dict) else {}


if __name__ == "__main__":
    import os

    try:
        print(rules_path(load_stdin(), os.environ, os.getcwd()))
    except Exception:
        pass
