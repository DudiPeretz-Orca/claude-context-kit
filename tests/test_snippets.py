import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import install  # noqa: E402

SETTINGS = ROOT / "snippets" / "settings.example.json"


def load():
    return json.loads(SETTINGS.read_text())


def test_hook_entries_match_installer_constants():
    hooks = load()["hooks"]
    assert set(hooks) == set(install.KIT_HOOKS)
    for ev, entry in install.KIT_HOOKS.items():
        assert hooks[ev] == [entry]


def test_only_documented_keys_at_documented_defaults():
    data = load()
    assert set(data) == {"hooks", "idleCompaction"}
    assert data["idleCompaction"] is True


def test_claude_md_snippet_has_three_sections():
    text = (ROOT / "snippets" / "CLAUDE.md.snippet").read_text()
    for h in ("## Session rules", "## Compact instructions", "## Long sessions"):
        assert h in text


def test_flags_in_docs_exist_in_installer():
    import re

    src = (ROOT / "scripts" / "install.py").read_text()
    docs = (ROOT / "README.md").read_text() + (ROOT / "ADAPT.md").read_text()
    found = {
        f
        for line in docs.splitlines()
        if "install.py" in line
        for f in re.findall(r"--[a-z-]+", line.split("install.py", 1)[1])
    }
    assert {"--settings", "--dest"} <= found
    for flag in found:
        assert f'"{flag}"' in src, flag


def test_adapt_says_no_backup_line_when_nothing_changes():
    text = (ROOT / "ADAPT.md").read_text()
    assert "no `Backup:` line" in text


def test_gitignore_and_ci_hygiene():
    assert ".context-kit/" in (ROOT / ".gitignore").read_text().split()
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "timeout-minutes:" in ci
    docs = (ROOT / "README.md").read_text() + (ROOT / "ADAPT.md").read_text()
    assert "Edit(**/.context-kit/session-rules/**)" in docs
    assert "Edit(/.context-kit/session-rules/**)" in docs
    assert "https://code.claude.com/docs/en/permissions" in docs
    assert "Write(" not in docs.replace("not `Write(...)`", "")


def test_no_repo_url_placeholder_left():
    for name in ("README.md", "ADAPT.md"):
        assert "<repo-url>" not in (ROOT / name).read_text(), name
        assert "github.com/OWNER/" not in (ROOT / name).read_text(), name
    assert "https://github.com/DudiPeretz-Orca/claude-context-kit" in (ROOT / "README.md").read_text()
