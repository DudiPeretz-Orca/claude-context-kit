# claude-context-kit

A small kit of Claude Code hooks and snippets that keep the rules you state during a session alive across context compaction.

Facts below were checked against Claude Code 2.1.332 on 2026-12-05. See [docs/research/compaction-facts.md](docs/research/compaction-facts.md) for sources.

## The problem

Users report that after auto-compaction Claude forgets constraints they gave earlier in the session, and that long sessions get expensive as the context keeps growing ([discussion thread](https://www.reddit.com/r/ClaudeCode/comments/1ybbufb/psa_autocompaction_is_a_huge_source_of_claude/)). The summary is written by the model and has no idea which of your instructions were hard rules.

This kit gives each session a rules file on disk. Claude appends your rules to it as you state them. A `SessionStart` hook announces the file's path and, after compaction, injects its contents. A `PreCompact` hook tells the summarizer to keep your rules verbatim.

## What survives compaction

From the [context window docs](https://code.claude.com/docs/en/context-window.md#what-survives-compaction):

| Item | After compaction |
|---|---|
| System prompt and output style | Still apply |
| Project-root `CLAUDE.md` and unscoped rules | Re-injected from disk |
| Nested `CLAUDE.md` in subdirectories | Reloaded on demand, when Claude next reads files in that subtree |
| `.claude/rules` with `paths:` frontmatter | Reloaded on demand |
| Auto memory (`MEMORY.md`) | Re-injected from disk |
| Invoked skill bodies | Re-injected, capped at 5,000 tokens per skill and 25,000 total |
| Files Claude read or edited | Up to five re-read, most recently modified first |
| Plan from plan mode | Re-injected from disk |
| Context hooks added earlier | Summarized away |
| What you said in conversation | Only what the summary kept, which is why this kit exists |

## What the kit installs

- `hooks/session-rules.sh` (`SessionStart`, matcher `startup|resume|clear|compact`): prints the per-session rules file path. On `compact` it also injects the file contents (at most 8000 bytes; a longer file keeps its newest rules and tells Claude to read the full file). The docs say `SessionStart` output reaches context.
- `hooks/precompact-instructions.sh` (`PreCompact`, matcher `manual|auto`): its stdout becomes instructions for the compaction summary. It never exits 2, which would block compaction.
- Rules file: `<project dir>/.context-kit/session-rules/<session_id>.md`, where the project dir is `$CLAUDE_PROJECT_DIR`, else the `cwd` in the hook's stdin, else `$PWD`, one per session, so two sessions in the same project do not overwrite each other. After compaction the hook also looks for the same session's file in the repo's other git worktrees, in case Claude saved it there.

Both hooks print nothing and exit 0 on any error, so they cannot block start-up or compaction. No `timeout` is set on the hook entries, so the docs default for command hooks (600 seconds) applies.

## Requirements

- bash and `python3` 3.9 or newer, reachable on the `PATH` that Claude Code gives its hooks (not only in your interactive shell; a version-manager shim that exists only in your shell will not count).
- macOS or Linux. The hooks were verified on macOS bash 3.2 with Python 3.9. Windows is untested.
- Claude Code 2.1.290 or newer if you want `idleCompaction`.

If `python3` is missing on the hook `PATH`, the hooks print nothing and your rules are not re-injected after compaction, with no error shown. Check with `command -v python3 && python3 --version` first.

## Quick start

```bash
git clone https://github.com/DudiPeretz-Orca/claude-context-kit
cd claude-context-kit
python3 scripts/install.py --dry-run     # prints a diff of settings.json, writes nothing
python3 scripts/install.py               # copies hooks to ~/.claude/context-kit and merges settings
```

The installer writes a timestamped backup `settings.json.bak-YYYYmmddHHMMSS` before changing an existing file and prints `Backup: <path>`, keeps all your existing hook entries, and is idempotent. If `settings.json` is invalid JSON it stops and writes nothing.

Then paste [snippets/CLAUDE.md.snippet](snippets/CLAUDE.md.snippet) into your project-root `CLAUDE.md` (the docs confirm that file is re-injected after compaction; `~/.claude/CLAUDE.md` is an option too, but that is not covered by the checked docs). It tells Claude to record rules in the file, adds a `Compact instructions` section (the docs say a `CLAUDE.md` section with that title steers the summary, useful if you skip hooks), and a `Long sessions` section.

Tip: add `.context-kit/` to your project's `.gitignore`. Rules files build up, one per session, and nothing cleans them up; delete old ones whenever you like.

## Settings

[snippets/settings.example.json](snippets/settings.example.json) holds the hook entries (identical to what the installer writes; a test enforces this) and `idleCompaction` at its documented default. JSON has no comments, so the trade-offs are here. The installer does not change these keys.

| Key | Default | Trade-off |
|---|---|---|
| `autoCompactEnabled` | `true` | Setting `false` stops auto-compaction (and idle compaction); only manual `/compact` compacts then, so you must watch the context yourself. Not in the snippet. |
| `autoCompactWindow` | unset, meaning "auto" | Tokens, minimum `100000`. Auto is about 400K on current 1M-window models. A lower value compacts earlier, so context stays smaller but summaries happen more often. Left out of the snippet because the default is unset; add it yourself if you want a value. |
| `idleCompaction` | `true` | Needs v2.1.290+. Documented conditions: interactive session, auto-compaction on, one-hour prompt cache TTL, context at or above 200000 tokens, and about one hour idle. `false` opts out. Whether the `PreCompact` hook fires for idle compaction is unverified; the hook matcher covers only `manual` and `auto`. |

## How to verify

1. Run the hooks by hand with sample stdin (adjust the path if you used a non-default `--dest`):

   ```bash
   echo '{"session_id":"demo","source":"compact","cwd":"'"$PWD"'"}' | ~/.claude/context-kit/hooks/session-rules.sh
   echo '{"session_id":"demo"}' | ~/.claude/context-kit/hooks/precompact-instructions.sh
   ```

   The first prints JSON containing the rules file path. The second prints the summary instructions. Both exit 0.
2. In a real session: state a rule ("always use tabs in this repo"), then check that it appears in a file under `.context-kit/session-rules/` (the newest one: `ls -t .context-kit/session-rules/ | head -1`). The rules live outside `.claude/` on purpose: Claude Code treats `.claude/` as a protected path, and allow rules cannot pre-approve writes there (headless runs refuse them). `.context-kit/` is not protected. In headless runs, `acceptEdits` mode wrote there without asking and the default mode refused; an interactive session in default mode probably asks, but that has not been checked.
   Optional allow rule to skip a prompt, per the [permissions docs](https://code.claude.com/docs/en/permissions) ("How path patterns match"; edit rules cover all built-in file-edit tools, so use `Edit(...)`, not `Write(...)`). Add one of these to `permissions.allow`:
   - (a) one project, in the project's `.claude/settings.json`, where a leading `/` means the project root: `Edit(/.context-kit/session-rules/**)`
   - (b) every project, in `~/.claude/settings.json`, where a leading `/` would mean `~/.claude/`, so use the any-depth form: `Edit(**/.context-kit/session-rules/**)`

   **Neither rule has been verified interactively.** The kit's end-to-end run was headless, and headless Claude Code ignores project-level rules until the workspace trust dialog is accepted. The install on the maintainer's own machine will check them; until then treat them as documented, not tested.
3. Run `/compact`, then ask Claude "which rules are active?". It should list your rule. If it does not, check that the post-compaction `SessionStart` hook pointed at the same rules file.

## Uninstall

```bash
python3 scripts/install.py --uninstall
```

This removes only the kit's entries from `settings.json` (after a backup). The copied files in `~/.claude/context-kit` and any rules files are left in place; delete them yourself if you want them gone.

## Why not a cache warmer

A keep-alive that pings the session to keep the prompt cache warm spends usage to save usage. The docs price a cache read at 0.1x the base input price on most models, a 5-minute write at 1.25x and a 1-hour write at 2x, so every keep-alive ping is paid for whether or not you come back. This kit does not touch the cache; it only makes sure what you said survives when compaction happens.

## License

MIT
