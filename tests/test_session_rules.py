import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "session-rules.sh"
MARK = "[truncated: full file at"


def run(stdin, project, extra_env=None):
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(project)}
    env.update(extra_env or {})
    return subprocess.run(
        ["bash", str(HOOK)], input=stdin, capture_output=True, text=True, env=env, cwd=str(project)
    )


def ctx(proc):
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    out = data["hookSpecificOutput"]
    assert out["hookEventName"] == "SessionStart"
    return out["additionalContext"]


def payload(sid, source):
    return json.dumps({"session_id": sid, "source": source})


def write_rules(project, sid, text):
    d = project / ".context-kit" / "session-rules"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{sid}.md").write_text(text)


def test_startup_announces_path(tmp_path):
    write_rules(tmp_path, "abc", "- secret rule\n")
    c = ctx(run(payload("abc", "startup"), tmp_path))
    assert ".context-kit/session-rules/abc.md" in c
    assert "append it there as a bullet" in c
    assert "secret rule" not in c


def test_compact_injects_contents(tmp_path):
    write_rules(tmp_path, "abc", "- never touch prod\n")
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert "Rules agreed earlier in this session (re-injected after compaction):" in c
    assert "- never touch prod" in c


def test_compact_missing_file_only_path(tmp_path):
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert ".context-kit/session-rules/abc.md" in c
    assert "re-injected" not in c


def test_compact_empty_file_only_path(tmp_path):
    write_rules(tmp_path, "abc", "  \n")
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert "re-injected" not in c


def test_sessions_isolated(tmp_path):
    write_rules(tmp_path, "a", "- rule A\n")
    write_rules(tmp_path, "b", "- rule B\n")
    c = ctx(run(payload("a", "compact"), tmp_path))
    assert "rule A" in c and "rule B" not in c


def test_truncates_at_8000_bytes(tmp_path):
    write_rules(tmp_path, "abc", "- é long rule line\n" * 1500)
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert len(c.encode()) <= 8000
    assert c.rstrip().endswith("]")
    assert MARK in c.splitlines()[-1]
    assert ".context-kit/session-rules/abc.md]" in c.splitlines()[-1]


def test_bad_stdin_exits_zero(tmp_path):
    base = (tmp_path / ".context-kit" / "session-rules").resolve()
    cases = [
        ("", "default.md"),
        ("not json", "default.md"),
        ("[1,2]", "default.md"),
        (payload("../../etc/x", "compact"), "etcx.md"),
    ]
    for stdin, name in cases:
        p = run(stdin, tmp_path)
        assert p.returncode == 0
        c = ctx(p)
        path = Path(c.split("Session rules file: ")[1].split(". When")[0])
        assert ".." not in path.parts
        assert path.parent.resolve() == base
        assert path.name == name


def test_project_dir_falls_back_to_stdin_cwd(tmp_path):
    env = {"PATH": os.environ["PATH"]}
    p = subprocess.run(
        ["bash", str(HOOK)],
        input=json.dumps({"session_id": "s", "source": "startup", "cwd": str(tmp_path)}),
        capture_output=True, text=True, env=env, cwd="/",
    )
    assert str(tmp_path) in ctx(p)


def test_rules_path_cli(tmp_path):
    p = subprocess.run(
        ["python3", "-I", str(ROOT / "hooks" / "rules_path.py")],
        input=payload("x/y", "startup"), capture_output=True, text=True,
        env={"CLAUDE_PROJECT_DIR": str(tmp_path), "PATH": os.environ["PATH"]},
    )
    assert p.stdout.strip() == str(tmp_path / ".context-kit/session-rules/xy.md")


def test_huge_file_is_truncated(tmp_path):
    write_rules(tmp_path, "abc", "- r\n" * 2_000_000)
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert len(c.encode()) <= 8000
    assert MARK in c.splitlines()[-1]
