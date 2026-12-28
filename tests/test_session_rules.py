import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "session-rules.sh"
MARK = "[older rules omitted: read the full file at"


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


def test_truncation_keeps_newest_rules(tmp_path):
    write_rules(tmp_path, "abc", "".join(f"- rule {i:04d} é\n" for i in range(1500)))
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert len(c.encode()) <= 8000
    assert "- rule 1499 é" in c
    assert "- rule 0000" not in c
    assert "\ufffd" not in c
    lines = c.splitlines()
    i = next(n for n, line in enumerate(lines) if MARK in line)
    assert ".context-kit/session-rules/abc.md" in lines[i]
    assert all(line.startswith("- rule ") for line in lines[i + 1:])


def test_truncation_does_not_start_inside_a_multiline_bullet(tmp_path):
    write_rules(tmp_path, "abc", "".join(f"- rule {i}\n  detail {i}\n" for i in range(1500)))
    c = ctx(run(payload("abc", "compact"), tmp_path))
    lines = c.splitlines()
    i = next(n for n, line in enumerate(lines) if MARK in line)
    assert lines[i + 1].startswith("- rule ")
    assert lines[-1] == "  detail 1499"


def test_single_oversized_line_keeps_its_end(tmp_path):
    write_rules(tmp_path, "abc", "- " + "é" * 9000 + " END\n")
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert len(c.encode()) <= 8000
    assert c.rstrip().endswith("END")
    assert "\ufffd" not in c


def git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=str(cwd), check=True, capture_output=True,
    )


def repo_with_worktree(tmp_path):
    main, wt = tmp_path / "main", tmp_path / "wt"
    main.mkdir()
    git(main, "init", "-q")
    git(main, "commit", "-q", "--allow-empty", "-m", "x")
    git(main, "worktree", "add", "-q", str(wt))
    return main, wt


def test_announces_absolute_path_wording(tmp_path):
    c = ctx(run(payload("abc", "startup"), tmp_path))
    assert "exact absolute path" in c


def test_compact_finds_rules_saved_in_worktree(tmp_path):
    main, wt = repo_with_worktree(tmp_path)
    write_rules(wt, "abc", "- worktree rule\n")
    write_rules(wt, "other", "- other session rule\n")
    c = ctx(run(payload("abc", "compact"), main))
    assert "- worktree rule" in c
    assert "other session rule" not in c
    assert str(wt / ".context-kit/session-rules/abc.md") in c
    assert f"Session rules file: {main}/.context-kit/session-rules/abc.md" in c


def test_compact_merges_main_and_worktree_rules(tmp_path):
    main, wt = repo_with_worktree(tmp_path)
    write_rules(main, "abc", "- main rule\n")
    write_rules(wt, "abc", "- worktree rule\n")
    c = ctx(run(payload("abc", "compact"), main))
    assert c.count("- main rule") == 1 and c.count("- worktree rule") == 1


def test_oversized_file_does_not_hide_the_other_location(tmp_path):
    main, wt = repo_with_worktree(tmp_path)
    write_rules(main, "abc", "- main rule\n" * 2000)
    write_rules(wt, "abc", "- worktree rule\n" * 2000)
    c = ctx(run(payload("abc", "compact"), main))
    assert len(c.encode()) <= 8000
    assert "- main rule" in c and "- worktree rule" in c


def test_missing_session_id_does_not_search_worktrees(tmp_path):
    main, wt = repo_with_worktree(tmp_path)
    write_rules(wt, "default", "- someone else\n")
    c = ctx(run(json.dumps({"source": "compact"}), main))
    assert "someone else" not in c


def test_compact_works_when_git_fails(tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "git").write_text("#!/bin/sh\nexit 1\n")
    (fake / "git").chmod(0o755)
    write_rules(tmp_path, "abc", "- kept\n")
    env = {"PATH": f"{fake}:{os.environ['PATH']}"}
    assert "- kept" in ctx(run(payload("abc", "compact"), tmp_path, env))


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
    write_rules(tmp_path, "abc", "- r\n" * 2_000_000 + "- newest\n")
    c = ctx(run(payload("abc", "compact"), tmp_path))
    assert len(c.encode()) <= 8000
    assert MARK in c
    assert c.rstrip().endswith("- newest")
