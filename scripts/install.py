#!/usr/bin/env python3
"""Merge the kit's hooks into a Claude Code settings.json (idempotent)."""
import argparse
import difflib
import json
import os
import shlex
import shutil
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_SETTINGS = "~/.claude/settings.json"
DEFAULT_DEST = "~/.claude/context-kit"
DEFAULT_CMD_DIR = "$HOME/.claude/context-kit/hooks"  # literal: the shell expands it

# (event, matcher, script name). Single source for the settings entries.
KIT_HOOK_SPECS = {
    "SessionStart": ("startup|resume|clear|compact", "session-rules.sh"),
    "PreCompact": ("manual|auto", "precompact-instructions.sh"),
}

KIT_HOOKS = {
    ev: {
        "matcher": matcher,
        "hooks": [{"type": "command", "command": f"{DEFAULT_CMD_DIR}/{name}"}],
    }
    for ev, (matcher, name) in KIT_HOOK_SPECS.items()
}

SUGGESTIONS = (
    "Suggestions (not applied; set them yourself in settings.json if you want them):\n"
    '  "autoCompactWindow": <tokens, minimum 100000>  # compact earlier than the default\n'
    '  "idleCompaction": false                        # opt out of idle compaction\n'
)


def kit_entries(cmd_dir):
    out = {}
    for ev, entry in KIT_HOOKS.items():
        e = json.loads(json.dumps(entry))
        e["hooks"][0]["command"] = f"{cmd_dir}/{KIT_HOOK_SPECS[ev][1]}"
        out[ev] = e
    return out


class ShapeError(ValueError):
    pass


def check_shape(data):
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ShapeError('"hooks" must be an object')
    for ev, groups in hooks.items():
        if not isinstance(groups, list):
            raise ShapeError(f'"hooks.{ev}" must be a list')
        for g in groups:
            if not isinstance(g, dict) or not isinstance(g.get("hooks", []), list):
                raise ShapeError(f'"hooks.{ev}" entries must be objects with a "hooks" list')
            if not all(isinstance(h, dict) for h in g.get("hooks", [])):
                raise ShapeError(f'"hooks.{ev}" hook items must be objects')


def reject_duplicates(pairs):
    keys = [k for k, _ in pairs]
    dup = {k for k in keys if keys.count(k) > 1}
    if dup:
        raise ShapeError(f"duplicate JSON keys: {', '.join(sorted(dup))}")
    return dict(pairs)


def merge(data, entries):
    hooks = data.setdefault("hooks", {})
    for ev, entry in entries.items():
        groups = hooks.setdefault(ev, [])
        cmd = entry["hooks"][0]["command"]
        if not any(h.get("command") == cmd for g in groups for h in g.get("hooks", [])):
            groups.append(entry)


def unmerge(data, entries):
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return
    for ev, entry in entries.items():
        cmd = entry["hooks"][0]["command"]
        groups = hooks.get(ev)
        if not isinstance(groups, list):
            continue
        kept = []
        for g in groups:
            inner = g.get("hooks", [])
            rest = [h for h in inner if h.get("command") != cmd]
            if len(rest) == len(inner):
                kept.append(g)
            elif rest:
                kept.append({**g, "hooks": rest})
        if kept:
            hooks[ev] = kept
        else:
            del hooks[ev]
    if not hooks:
        del data["hooks"]


def dump(data):
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def copy_hooks(dest):
    src = Path(__file__).resolve().parent.parent / "hooks"
    out = dest / "hooks"
    out.mkdir(parents=True, exist_ok=True)
    for f in sorted(src.iterdir()):
        if not f.is_file():
            continue
        target = out / f.name
        shutil.copyfile(f, target)
        os.chmod(target, 0o755 if f.suffix == ".sh" else 0o644)


def atomic_write(path, text):
    """Write via a temp file beside the real target; path must already be resolved."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o7777)
        else:
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(tmp, 0o666 & ~mask)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_backup(path, beside=None):
    """Copy path to settings.json.bak-<ts>[-n], never overwriting, keeping the mode.

    The backup is named after and placed beside `beside` (default: path), so a
    symlinked settings file gets its backup in the link's directory.
    """
    beside = beside or path
    stamp = time.strftime("%Y%m%d%H%M%S")
    mode = path.stat().st_mode & 0o7777
    n = 0
    while True:
        bak = beside.with_name(f"{beside.name}.bak-{stamp}" + (f"-{n}" if n else ""))
        try:
            fd = os.open(bak, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            n += 1
            continue
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(path.read_bytes())
                out.flush()
                os.fsync(out.fileno())
            os.chmod(bak, mode)
            try:
                dfd = os.open(bak.parent, os.O_RDONLY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            except OSError:
                pass  # some filesystems cannot fsync a directory; the file itself is synced
        except BaseException:
            if os.path.exists(bak):
                os.unlink(bak)
            raise
        return bak


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Install or remove the context-kit hooks in a Claude Code settings.json.",
        epilog="With the default --dest the hook commands are written as the literal "
        f"'{DEFAULT_CMD_DIR}/<name>' (the shell expands $HOME). With any other --dest "
        "they are built from that path instead.",
    )
    p.add_argument("--settings", default=DEFAULT_SETTINGS, help=f"default {DEFAULT_SETTINGS}")
    p.add_argument("--dest", default=DEFAULT_DEST, help=f"default {DEFAULT_DEST}")
    p.add_argument("--dry-run", action="store_true", help="print a unified diff, write nothing")
    p.add_argument("--uninstall", action="store_true", help="remove only the kit's entries")
    args = p.parse_args(argv)

    link = Path(os.path.abspath(Path(args.settings).expanduser()))
    settings = Path(os.path.realpath(link))
    dest = Path(args.dest).expanduser()
    if dest.resolve() == Path(DEFAULT_DEST).expanduser().resolve():
        cmd_dir = DEFAULT_CMD_DIR
    else:
        cmd_dir = shlex.quote(f"{dest.resolve()}/hooks")
    entries = kit_entries(cmd_dir)

    original = None
    if settings.exists():
        original = settings.read_text(encoding="utf-8")
        try:
            data = json.loads(original, object_pairs_hook=reject_duplicates)
            if not isinstance(data, dict):
                raise ShapeError("top level must be a JSON object")
            check_shape(data)
        except json.JSONDecodeError as e:
            print(f"error: {settings} is not valid JSON: line {e.lineno}, column {e.colno}: {e.msg}",
                  file=sys.stderr)
            return 2
        except ShapeError as e:
            print(f"error: {settings}: {e}", file=sys.stderr)
            return 2
    else:
        data = {}
    if args.uninstall and original is None:
        print(f"{settings} does not exist, nothing to uninstall")
        return 0

    (unmerge if args.uninstall else merge)(data, entries)
    new = dump(data)

    if args.dry_run:
        diff = difflib.unified_diff(
            (original or "").splitlines(keepends=True), new.splitlines(keepends=True),
            fromfile=str(settings), tofile=f"{settings} (new)")
        sys.stdout.writelines(diff)
        return 0

    if not args.uninstall:
        copy_hooks(dest)
    if original is None or json.loads(original) != json.loads(new):
        if original is not None:
            print(f"Backup: {write_backup(settings, beside=link)}")
        atomic_write(settings, new)
        if original is None:
            print(f"Created {settings}")
        else:
            print(f"Updated {settings} (the file is rewritten with 2-space indentation)")
    else:
        print(f"{settings} already up to date")
    if not args.uninstall:
        print(SUGGESTIONS, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
