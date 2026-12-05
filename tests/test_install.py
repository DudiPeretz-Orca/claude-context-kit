import json
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import install  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


@pytest.fixture
def env(tmp_path):
    dest = tmp_path / "kit"
    settings = tmp_path / "settings.json"

    def run(*extra):
        return install.main(["--settings", str(settings), "--dest", str(dest), *extra])

    return run, settings, dest


def commands(data, event):
    return [h["command"] for g in data["hooks"][event] for h in g["hooks"]]


def kit_cmds(dest):
    return {
        "SessionStart": f"{dest}/hooks/session-rules.sh",
        "PreCompact": f"{dest}/hooks/precompact-instructions.sh",
    }


def test_creates_settings_when_missing(env):
    run, settings, dest = env
    assert run() == 0
    data = json.loads(settings.read_text())
    for ev, cmd in kit_cmds(dest).items():
        assert commands(data, ev) == [cmd]
    assert data["hooks"]["SessionStart"][0]["matcher"] == "startup|resume|clear|compact"
    assert data["hooks"]["PreCompact"][0]["matcher"] == "manual|auto"
    assert not list(settings.parent.glob("settings.json.bak-*"))


def test_copies_hooks_with_modes(env):
    run, _, dest = env
    run()
    assert stat.S_IMODE((dest / "hooks/session-rules.sh").stat().st_mode) == 0o755
    assert stat.S_IMODE((dest / "hooks/precompact-instructions.sh").stat().st_mode) == 0o755
    assert stat.S_IMODE((dest / "hooks/rules_path.py").stat().st_mode) == 0o644
    assert not (dest / "hooks/__pycache__").exists()


def test_default_dest_command_is_literal_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = tmp_path / "s.json"
    assert install.main(["--settings", str(settings)]) == 0
    data = json.loads(settings.read_text())
    assert commands(data, "SessionStart") == ["$HOME/.claude/context-kit/hooks/session-rules.sh"]
    assert (tmp_path / ".claude/context-kit/hooks/session-rules.sh").exists()


def test_preserves_existing_hooks(env):
    run, settings, dest = env
    shutil.copy(FIX / "with_hooks.json", settings)
    orig = json.loads(settings.read_text())
    run()
    data = json.loads(settings.read_text())
    assert data["theme"] == "dark"
    assert data["hooks"]["PostCompact"] == orig["hooks"]["PostCompact"]
    assert data["hooks"]["SessionStart"][0] == orig["hooks"]["SessionStart"][0]
    assert len(data["hooks"]["SessionStart"]) == 2
    assert list(data) == ["hooks", "theme"]


def test_idempotent(env):
    run, settings, dest = env
    shutil.copy(FIX / "with_hooks.json", settings)
    run()
    first = settings.read_text()
    run()
    assert settings.read_text() == first
    data = json.loads(first)
    for ev, cmd in kit_cmds(dest).items():
        assert commands(data, ev).count(cmd) == 1


def test_backup_written(env):
    run, settings, _ = env
    shutil.copy(FIX / "with_hooks.json", settings)
    original = settings.read_bytes()
    run()
    baks = list(settings.parent.glob("settings.json.bak-*"))
    assert len(baks) == 1
    assert baks[0].read_bytes() == original


def test_invalid_json_fails_fast(env, capsys):
    run, settings, dest = env
    shutil.copy(FIX / "invalid.json", settings)
    original = settings.read_bytes()
    assert run() == 2
    err = capsys.readouterr().err
    assert str(settings) in err
    assert "line 4" in err
    assert settings.read_bytes() == original
    assert not list(settings.parent.glob("settings.json.bak-*"))
    assert not dest.exists()


def test_dry_run_writes_nothing(env, capsys):
    run, settings, dest = env
    shutil.copy(FIX / "with_hooks.json", settings)
    original = settings.read_bytes()
    assert run("--dry-run") == 0
    out = capsys.readouterr().out
    assert "+++" in out and "session-rules.sh" in out
    assert settings.read_bytes() == original
    assert not list(settings.parent.glob("settings.json.bak-*"))
    assert not dest.exists()


def test_uninstall_removes_only_kit_entries(env):
    run, settings, _ = env
    shutil.copy(FIX / "with_hooks.json", settings)
    orig = json.loads(settings.read_text())
    run()
    assert run("--uninstall") == 0
    assert json.loads(settings.read_text()) == orig


def test_suggestions_printed_never_written(env, capsys):
    run, settings, _ = env
    run()
    out = capsys.readouterr().out
    assert "autoCompactWindow" in out and "idleCompaction" in out
    data = json.loads(settings.read_text())
    assert "autoCompactWindow" not in data and "idleCompaction" not in data


def test_symlinked_settings_stays_symlink(tmp_path):
    real = tmp_path / "dotfiles" / "settings.json"
    real.parent.mkdir()
    real.write_text("{}\n")
    link = tmp_path / "settings.json"
    link.symlink_to(real)
    assert install.main(["--settings", str(link), "--dest", str(tmp_path / "kit")]) == 0
    assert link.is_symlink()
    assert "session-rules.sh" in real.read_text()


def test_mode_0600_kept_on_file_and_backup(env):
    run, settings, _ = env
    settings.write_text("{}\n")
    settings.chmod(0o600)
    run()
    assert stat.S_IMODE(settings.stat().st_mode) == 0o600
    (bak,) = settings.parent.glob("settings.json.bak-*")
    assert stat.S_IMODE(bak.stat().st_mode) == 0o600


def test_same_second_backups_distinct(env, monkeypatch):
    run, settings, _ = env
    monkeypatch.setattr(install.time, "strftime", lambda fmt: "20260101000000")
    settings.write_text('{"a": 1}\n')
    run()
    run("--uninstall")
    baks = sorted(settings.parent.glob("settings.json.bak-*"))
    assert len(baks) == 2
    assert any(b.read_text() == '{"a": 1}\n' for b in baks)


def test_backup_name_format(env):
    import re
    run, settings, _ = env
    settings.write_text("{}\n")
    run()
    (bak,) = settings.parent.glob("settings.json.bak-*")
    assert re.fullmatch(r"settings\.json\.bak-\d{14}", bak.name)


def test_uninstall_missing_file_is_noop(env):
    run, settings, _ = env
    assert run("--uninstall") == 0
    assert not settings.exists()


@pytest.mark.parametrize("body", [
    '{"hooks": []}', '{"hooks": {"SessionStart": {}}}',
    '{"hooks": {"SessionStart": ["x"]}}', '{"hooks": {"SessionStart": [{"hooks": ["x"]}]}}',
    '[1]', '{"a": 1, "a": 2}',
])
def test_malformed_shape_exits_2(env, capsys, body):
    run, settings, dest = env
    settings.write_text(body)
    assert run() == 2
    assert "Traceback" not in capsys.readouterr().err
    assert settings.read_text() == body
    assert not list(settings.parent.glob("settings.json.bak-*"))


def test_non_ascii_preserved(env):
    run, settings, _ = env
    settings.write_text('{"note": "café"}\n', encoding="utf-8")
    run()
    assert "café" in settings.read_text(encoding="utf-8")


def test_existing_empty_object_gets_backup_and_write(env):
    run, settings, dest = env
    shutil.copy(FIX / "empty.json", settings)
    run()
    assert len(list(settings.parent.glob("settings.json.bak-*"))) == 1
    assert commands(json.loads(settings.read_text()), "SessionStart")


def test_dest_with_space_is_quoted_and_uninstalls(tmp_path):
    dest = tmp_path / "my kit"
    settings = tmp_path / "s.json"
    argv = ["--settings", str(settings), "--dest", str(dest)]
    install.main(argv)
    cmd = commands(json.loads(settings.read_text()), "SessionStart")[0]
    import shlex
    assert shlex.split(cmd) == [f"{dest.resolve()}/hooks/session-rules.sh"]
    install.main([*argv, "--uninstall"])
    assert json.loads(settings.read_text()) == {}


def test_uninstall_dest_mismatch_keeps_entries(tmp_path):
    settings = tmp_path / "s.json"
    install.main(["--settings", str(settings), "--dest", str(tmp_path / "a")])
    before = settings.read_text()
    install.main(["--settings", str(settings), "--dest", str(tmp_path / "b"), "--uninstall"])
    assert settings.read_text() == before


def test_dry_run_uninstall_writes_nothing(env, capsys):
    run, settings, _ = env
    run()
    before = settings.read_text()
    n = len(list(settings.parent.glob("settings.json.bak-*")))
    assert run("--dry-run", "--uninstall") == 0
    assert "---" in capsys.readouterr().out
    assert settings.read_text() == before
    assert len(list(settings.parent.glob("settings.json.bak-*"))) == n


def test_backup_path_printed(env, capsys):
    run, settings, _ = env
    settings.write_text("{}\n")
    run()
    (bak,) = settings.parent.glob("settings.json.bak-*")
    assert f"Backup: {bak}" in capsys.readouterr().out


def test_created_file_has_no_rewritten_notice_and_mode_0644(env, capsys):
    run, settings, _ = env
    old = os.umask(0o022)
    try:
        run()
    finally:
        os.umask(old)
    out = capsys.readouterr().out
    assert "Created" in out and "rewritten" not in out
    assert stat.S_IMODE(settings.stat().st_mode) == 0o644


def test_updated_file_keeps_rewritten_notice(env, capsys):
    run, settings, _ = env
    settings.write_text("{}\n")
    run()
    assert "rewritten" in capsys.readouterr().out


def test_symlink_backup_lands_beside_link(tmp_path):
    real = tmp_path / "dotfiles" / "settings.json"
    real.parent.mkdir()
    real.write_text("{}\n")
    d = tmp_path / "claude"
    d.mkdir()
    link = d / "settings.json"
    link.symlink_to(real)
    assert install.main(["--settings", str(link), "--dest", str(tmp_path / "kit")]) == 0
    assert len(list(d.glob("settings.json.bak-*"))) == 1
    assert not list(real.parent.glob("settings.json.bak-*"))


def test_failed_backup_removes_partial_and_fsyncs(tmp_path, monkeypatch):
    s = tmp_path / "settings.json"
    s.write_text("{}\n")
    synced = []
    real_fsync = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])
    install.write_backup(s)
    assert synced
    for b in tmp_path.glob("settings.json.bak-*"):
        b.unlink()

    def boom(path, mode):
        raise OSError("disk full")

    monkeypatch.setattr(os, "chmod", boom)
    with pytest.raises(OSError):
        install.write_backup(s)
    assert not list(tmp_path.glob("settings.json.bak-*"))


def test_backup_fsyncs_its_directory(tmp_path, monkeypatch):
    s = tmp_path / "settings.json"
    s.write_text("{}\n")
    dir_fds = []
    real_open = os.open
    real_fsync = os.fsync

    def spy_open(p, flags, *a, **k):
        fd = real_open(p, flags, *a, **k)
        if Path(p) == tmp_path:
            dir_fds.append(fd)
        return fd

    synced = []
    monkeypatch.setattr(os, "open", spy_open)
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])
    bak = install.write_backup(s)
    assert bak.exists()
    assert dir_fds and dir_fds[0] in synced


def test_backup_survives_directory_fsync_failure(tmp_path, monkeypatch):
    s = tmp_path / "settings.json"
    s.write_text("{}\n")
    dir_fds = []
    real_open, real_fsync = os.open, os.fsync

    def spy_open(p, flags, *a, **k):
        fd = real_open(p, flags, *a, **k)
        if Path(p) == tmp_path:
            dir_fds.append(fd)
        return fd

    def fsync(fd):
        if fd in dir_fds:
            raise OSError(22, "Invalid argument")
        return real_fsync(fd)

    monkeypatch.setattr(os, "open", spy_open)
    monkeypatch.setattr(os, "fsync", fsync)
    bak = install.write_backup(s)
    assert bak.read_text() == "{}\n"
