> Facts checked against Claude Code 2.1.332 on 2026-12-05. Re-check the linked docs pages before relying on them for a newer version.

# Claude Code compaction and context facts (checked against live docs, Claude Code 2.1.332)

Method: fetched code.claude.com/docs pages on 2026-12-05. Where a fetched excerpt was truncated and the detail was not seen, it is marked "not documented (not seen in fetched excerpt)". Treat that as "not confirmed", not as proof of absence.

## 1. Auto-compact settings, threshold, idle compaction, env vars, /config

Settings keys (source: https://code.claude.com/docs/en/settings-reference.md, and https://code.claude.com/docs/en/model-config.md#set-the-auto-compact-window)

| Key | Type / allowed values | Default | File scope | Per-session override |
|---|---|---|---|---|
| `autoCompactEnabled` | boolean true/false | `true` | Any file | `DISABLE_AUTO_COMPACT` turns it off for one session. "Either setting can turn it off, but neither can turn it back on." Also turns off idle compaction. Manual `/compact` still works when false. |
| `autoCompactWindow` | number of tokens, minimum 100000; capped at the model's context window | unset (Claude Code uses a per-model window) | Any file | `--autocompact` flag; `CLAUDE_CODE_AUTO_COMPACT_WINDOW` overrides both. `/autocompact` saves per-model value under `modelSettings.autoCompactWindow` (v2.1.288+), which beats the top-level key for that model. |
| `modelSettings.autoCompactWindow` | token count >= 100000, or `"auto"` | auto | per model in settings | Requires v2.1.288+ |
| `idleCompaction` | boolean true/false | `true` | Any file | `DISABLE_AUTO_COMPACT` also disables it. Requires v2.1.290+. |

Threshold: the value is a token count (`autoCompactWindow`, `--autocompact`, `/autocompact 500k`), not a percent in the settings file. Default with no setting: "auto", which on current 1M-window models is about 400K (compaction runs at about 367K); on Sonnet 4.6/Opus 4.6 without extended context, and with CLAUDE_CODE_DISABLE_1M_CONTEXT=1, it is the 200K boundary. Source: https://code.claude.com/docs/en/model-config.md#default-auto-compact-thresholds and #compaction-near-400k-on-a-1m-model

Percent threshold env var: `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`, integer 1-100, sets the percent of the auto-compact window at which auto-compaction triggers. "Applies to both main conversations and subagents." Source: https://code.claude.com/docs/en/env-vars.md (auto-compact section).

Other env vars:
- `CLAUDE_CODE_AUTO_COMPACT_WINDOW`: token count >= 100000; suffixes k/M need v2.1.304+. Overrides the settings key and flag. Source: env-vars.md and model-config.md#set-the-auto-compact-window
- `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS`: default 200000; values below 100000 raised to 100000; v2.1.290+. Source: env-vars.md (idle compaction section)
- `CLAUDE_CODE_MAX_CONTEXT_TOKENS`: overrides the window assumed for unrecognized model IDs (gateways). Source: model-config.md
- `CLAUDE_CODE_DISABLE_UNKNOWN_MODEL_WINDOW_ENFORCEMENT=1`: compact only on API too-long error for unknown model IDs. Source: env-vars.md
- `CLAUDE_CODE_DISABLE_1M_CONTEXT=1`: treat 1M models as 200K. Source: model-config.md#turn-off-1m-context
- `DISABLE_AUTO_COMPACT`, `DISABLE_COMPACT`: named in the settings reference and the model-config page (DISABLE_COMPACT disables all compaction). Exact accepted values not documented in the excerpts I saw.

Idle compaction: there is no idle-timeout key. Documented conditions: interactive session, auto-compaction on, one-hour prompt cache TTL, context at or above 200000 tokens (CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS), and about one hour idle. Source: settings-reference.md#idlecompaction. Idle timeout length as a configurable key: not documented.

/config rows: the settings-reference says a `/config` row for idleCompaction exists in v2.1.302+. The exact /config row label for auto-compact and idle compaction: not documented (not seen). The `/autocompact [size|auto]` slash command exists (model-config.md, costs.md). Source: https://code.claude.com/docs/en/context-window.md#when-your-context-fills-up

Full settings index: https://code.claude.com/docs/en/settings-reference.md

## 2. Hooks: PreCompact, PostCompact, SessionStart (matcher compact)

Source: https://code.claude.com/docs/en/hooks.md (and https://code.claude.com/docs/en/hooks-guide.md#re-inject-context-after-compaction)

Matchers: PreCompact and PostCompact use matcher values `manual` and `auto` ("what triggered compaction"). There is no documented `idle` matcher value. Idle compaction as a trigger for hooks: not documented.

PreCompact (fires before context compaction)
- Input JSON: common fields apply, including `transcript_path`. `trigger` and `custom_instructions` field names: not documented (not seen in fetched excerpt). No summary field documented.
- Stdout injection: on exit 0, "your stdout becomes instructions for the compaction summary." It is NOT documented as going into hookSpecificOutput.additionalContext. Stdout is also exempt from the 10,000-character file-saving rule.
- Can block: yes. Exit code 2 "Blocks compaction." Also top-level `{"decision": "block", "reason": "..."}`.
- Timeout: no PreCompact-specific default. General default for command hooks is 600 seconds (also 600 for http and mcp_tool; 30 for prompt; 60 for agent).

PostCompact (fires after compaction completes)
- Input JSON: not documented (not seen).
- Stdout / additionalContext injection: not documented. The decision-control table lists no decision control for PostCompact.
- Can block: no. Exit code 2 "Shows stderr to user only."
- Timeout: general 600 seconds for command hooks.

SessionStart (matcher `compact`, described as "Auto or manual compaction")
- Input JSON: common fields plus `source` and optionally `model`, `agent_type`, `session_title`. The source is "compact" for compaction. Also `seconds_since_last_response`, `context_tokens`, `prompt_cache_likely_expired`, `estimated_cache_write_usd` on resumed/forked sessions (v2.1.251+). No summary field.
- Injection into model context: YES. Plain-text stdout on exit 0 is added to context. `hookSpecificOutput.additionalContext` is added to context ("before the first prompt" for the start case). Per context-window page, SessionStart hooks matching `compact` "run them and adds their output to the compacted context."
- Can block: no. Exit code 2 shows stderr to the user only and the session proceeds.
- Timeout: general 600 seconds for command hooks.

Answer to "does hook output reach context": PreCompact stdout = steers the summary (instructions to the summarizer), not direct context; SessionStart(compact) stdout and additionalContext = reaches context; PostCompact = not documented.

## 3. Steering the compaction summary

Yes, four documented ways:
1. `/compact <instructions>` (example: `/compact focus on the auth bug fix`). Source: https://code.claude.com/docs/en/context-window.md#when-your-context-fills-up and costs.md#manage-context-proactively
2. A CLAUDE.md section titled "Compact instructions". Example text: "When you are using compact, please focus on test output and code changes". Source: https://code.claude.com/docs/en/costs.md#reduce-token-usage
3. PreCompact hook: stdout becomes instructions for the compaction summary (see section 2). Source: hooks.md
4. `/rewind` then "Summarize from here" / "Summarize up to here" to compact part of the conversation. Source: https://code.claude.com/docs/en/checkpointing.md#rewind-and-summarize
A settings key for summary wording: not documented.

## 4. What is reloaded after compaction

Source: https://code.claude.com/docs/en/context-window.md#what-survives-compaction (table)
- System prompt and output style: both still apply.
- Project-root CLAUDE.md and unscoped rules: re-injected from disk.
- Nested CLAUDE.md in subdirectories: reloaded ON DEMAND (when Claude next reads files in that subtree), not re-injected automatically.
- `.claude/rules` with `paths:` frontmatter: reloaded ON DEMAND. The page advises dropping `paths:` or moving the rule to project-root CLAUDE.md if it must persist.
- Auto memory (MEMORY.md): re-injected from disk.
- Skills: skill descriptions rebuilt from current skills and re-injected (v2.1.304+). Invoked skill bodies re-injected, capped at 5,000 tokens per skill and 25,000 total, oldest dropped first.
- Output styles: still apply (system prompt and output style row).
- Files Claude read or edited: up to five re-read, most recently modified first.
- Git status snapshot: fresh one read.
- Plan from plan mode: re-injected from disk.
- Background commands and background subagents: keep running.
- Context hooks added earlier: summarized away.

## 5. Prompt cache TTL and price multipliers

TTL and selection: https://code.claude.com/docs/en/prompt-caching.md#cache-lifetime and #which-ttl-each-request-gets
- Two buckets. Main conversation (interactive, `-p`, Agent SDK turns): one hour on a Claude subscription within plan usage; five minutes on API key, cloud provider, or once usage credits are drawn.
- Everything else (subagents, workflows, teammates, forks, compaction, session titles): five minutes by default, except server-controlled helper requests on subscriptions (one hour).
- Setting keys (any file, v2.1.242+): `promptCacheTtl` and `subagentPromptCacheTtl`, values "5m" or "1h", default unset. Source: https://code.claude.com/docs/en/settings-reference.md#promptcachettl
- Env vars: `CLAUDE_CODE_PROMPT_CACHE_TTL` (main), `CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL` (subagents), `ENABLE_PROMPT_CACHING_1H=1` (both buckets to 1h), `FORCE_PROMPT_CACHING_5M=1` (both to 5m; highest precedence).
- Precedence: FORCE_PROMPT_CACHING_5M > bucket env var > bucket setting > subagent frontmatter `cacheTtl` (v2.1.248+) > ENABLE_PROMPT_CACHING_1H > bucket default.
- Disable: `DISABLE_PROMPT_CACHING`, `DISABLE_PROMPT_CACHING_HAIKU/_SONNET/_OPUS/_FABLE` set to 1. Source: https://code.claude.com/docs/en/prompt-caching.md#disable-prompt-caching
- Verify TTL: `usage.cache_creation` in `claude -p "hello" --output-format json` shows `ephemeral_1h_input_tokens` and `ephemeral_5m_input_tokens`.

Price multipliers (source: https://platform.claude.com/docs/en/about-claude/pricing#prompt-caching)
- 5-minute cache write: 1.25x base input price
- 1-hour cache write: 2x base input price
- Cache read (hit): 0.1x base input price on most models; 0.05x on Opus 5.5 and Sonnet 5.5; 0.025x on Fable 5.1/5.2 and Mythos 5.1/5.2.
- Example per-MTok: Sonnet 5 base $2, 5m write $2.50, 1h write $4, read $0.20.

## Not documented / not confirmed
- PreCompact and PostCompact input field names beyond transcript_path (trigger, custom_instructions): not documented in fetched excerpts.
- PostCompact stdout/additionalContext behavior: not documented.
- Idle compaction timeout as a key: not documented.
- /config row labels for auto-compact and idle compaction: not documented in fetched excerpts.
- DISABLE_AUTO_COMPACT accepted values: not documented in fetched excerpts.
- Whether CLAUDE_AUTOCOMPACT_PCT_OVERRIDE is described as a default-changing setting relative to autoCompactWindow precedence: partly documented; precedence vs autoCompactWindow not seen.

## Permissions (source: https://code.claude.com/docs/en/permissions, "How path patterns match"; checked 2026-12-05)
- A `/path` rule is relative to the settings source: in a project's `.claude/settings.json` that is the project root; in `~/.claude/settings.json` it is `~/.claude/`.
- `path` or `./path` is relative to the current directory. `**/x/**` matches at any depth.
- Edit rules apply to all built-in file-edit tools; there is no need for a `Write` rule (a path-scoped `Write(...)` rule does not match).
- `.claude/` is a protected path and allow rules cannot pre-approve writes there; `.context-kit/` is not protected.
- Headless runs ignore project-level `permissions.allow` entries until the workspace trust dialog is accepted (observed with 2.1.332).
