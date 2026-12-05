import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "precompact-instructions.sh"


def run(stdin, project):
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(project)}
    return subprocess.run(
        ["bash", str(HOOK)], input=stdin, capture_output=True, text=True, env=env, cwd=str(project)
    )


def test_prints_instructions(tmp_path):
    p = run('{"session_id": "abc", "trigger": "auto"}', tmp_path)
    assert p.returncode == 0
    for phrase in ("verbatim", "open tasks", "raw tool output"):
        assert phrase in p.stdout
    assert str(tmp_path / ".context-kit" / "session-rules" / "abc.md") in p.stdout
    assert len(p.stdout.splitlines()) <= 10


def test_never_blocks(tmp_path):
    for bad in ["", "not json", "[1]", '{"session_id": "../../etc/passwd"}']:
        p = run(bad, tmp_path)
        assert p.returncode == 0
        assert "verbatim" in p.stdout
        assert ".." not in p.stdout


def test_bad_stdin_uses_default_md(tmp_path):
    p = run("not json", tmp_path)
    assert str(tmp_path / ".context-kit" / "session-rules" / "default.md") in p.stdout


def test_stdin_cwd_fallback(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    env = {"PATH": os.environ["PATH"]}
    p = subprocess.run(
        ["bash", str(HOOK)],
        input='{"session_id": "abc", "cwd": "%s"}' % proj,
        capture_output=True, text=True, env=env, cwd=str(tmp_path),
    )
    assert str(proj / ".context-kit" / "session-rules" / "abc.md") in p.stdout


@pytest.mark.parametrize("hook", ["precompact-instructions.sh", "session-rules.sh"])
def test_kit_rules_path_wins_over_decoy(tmp_path, hook):
    decoy = tmp_path / "decoy"
    decoy.mkdir()
    (decoy / "rules_path.py").write_text(
        "from pathlib import Path\n"
        "def rules_path(*a): return Path('/DECOY')\n"
        "def load_stdin(): return {}\n"
    )
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(tmp_path), "PYTHONPATH": str(decoy)}
    p = subprocess.run(
        ["bash", str(ROOT / "hooks" / hook)],
        input='{"session_id": "abc"}', capture_output=True, text=True, env=env, cwd=str(decoy),
    )
    assert p.returncode == 0
    assert "/DECOY" not in p.stdout
    assert "session-rules/abc.md" in p.stdout
