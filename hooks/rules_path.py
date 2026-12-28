"""Single source of truth for the per-session rules file path.

Library: rules_path(stdin_obj, env, pwd) -> Path
CLI:     python3 -I rules_path.py  (hook JSON on stdin, prints the path)
"""
import json
import os
import re
import subprocess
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


def worktree_paths(path):
    """Existing files for the same session in the repo's other worktrees.

    Claude sometimes saves the file relative to the worktree it is working in,
    while the hook path is fixed to the project directory.
    """
    if path.stem == "default":  # no session id: the file could be anyone's
        return []
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    try:
        out = subprocess.run(
            ["git", "-C", str(path.parents[2]), "worktree", "list", "--porcelain"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            timeout=5, env=env,
        ).stdout.decode("utf-8", "surrogateescape")
    except (OSError, subprocess.SubprocessError):
        return []
    seen, found = {path.resolve()}, []
    for line in out.splitlines():
        if not line.startswith("worktree "):
            continue
        other = Path(line[len("worktree "):]) / ".context-kit" / "session-rules" / path.name
        try:
            if other.is_file() and other.resolve() not in seen:
                seen.add(other.resolve())
                found.append(other)
        except OSError:
            continue
    return found


def read_tail(path, room):
    """The file if it fits in room bytes, else a marker plus its newest rules."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            if size <= room:
                f.seek(0)
                return f.read(room).decode("utf-8", "ignore")
            mark = "[older rules omitted: read the full file at %s]\n" % path
            keep = max(room - len(mark.encode()), 0)
            f.seek(size - keep)
            data = f.read(keep)
    except OSError:
        return ""
    # Start at a bullet, else at a line, else (one huge line) mid-line.
    for sep in (b"\n- ", b"\n"):
        i = data.find(sep)
        if 0 <= i < len(data) - 1:
            data = data[i + 1:]
            break
    return mark + data.decode("utf-8", "ignore")


def collect_rules(path, room):
    """Rules from every location, sharing room bytes so none hides another."""
    sized = []
    for p in [path] + worktree_paths(path):
        try:
            sized.append((p.stat().st_size, p))
        except OSError:
            continue
    parts = {}
    for left, (_, p) in zip(range(len(sized), 0, -1), sorted(sized)):
        label = "" if p == path else "Saved in another worktree, %s:\n" % p
        text = read_tail(p, room // left - len(label.encode()) - 1)
        if text.strip():
            parts[p] = label + text.rstrip("\n") + "\n"
            room -= len(parts[p].encode())
    return "".join(parts[p] for _, p in sized if p in parts)


if __name__ == "__main__":
    try:
        print(rules_path(load_stdin(), os.environ, os.getcwd()))
    except Exception:
        pass
