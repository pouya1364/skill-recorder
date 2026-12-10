# Claude Code transcript format (as observed)

Verified against Claude Code 2.1.x transcripts on 2026-12-10. The format is
undocumented and changes between releases: the parser treats every field as
optional and skips anything it does not recognise.

## Location

```
~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl
~/.claude/projects/<encoded-cwd>/<sessionId>/subagents/agent-<id>.jsonl
~/.claude/projects/<encoded-cwd>/memory/            (not transcripts)
```

`<encoded-cwd>` is the session's working directory with every character that
is not `[A-Za-z0-9]` replaced by `-`, e.g. `/Users/me/Projects/PHP/jwt-auth`
becomes `-Users-me-Projects-PHP-jwt-auth`.

## Lines

One JSON object per line. Every line has `type`. Observed types:

| type | relevant? | notes |
|---|---|---|
| `user` | yes | prompts **and** tool results (see below) |
| `assistant` | yes | text, thinking, `tool_use` blocks |
| `system` | no | hook summaries, compaction boundary (`subtype`, `compactMetadata`) |
| `attachment` | no | hook output, IDE context |
| `ai-title`, `last-prompt`, `tools-used`, `pr-link`, `mode`, `cost-state` | no | per-session metadata |
| `api-request*`, `data-flow-records`, `session-owner`, `atis-latch`, `queue-operation`, `file-history-*`, `derived-from` | no | internal bookkeeping |

Common fields on `user` / `assistant` / `system` / `attachment` lines:
`uuid`, `parentUuid`, `timestamp` (ISO 8601, `Z`), `sessionId`, `cwd`,
`gitBranch`, `version`, `isSidechain`, `entrypoint`.

## user lines

`message.content` is either a string or a list of blocks.

- Real prompt: `origin.kind == "human"` (older lines lack `origin`; then
  assume human unless one of the markers below applies). Content is a list of
  `{"type":"text","text":...}` blocks. Hooks and the IDE inject **extra text
  blocks into the same message**, each wrapped in a tag:
  `<browser_instruction>`, `<ide_opened_file>`, `<ide_selection>`,
  `<system-reminder>`. Pasted text arrives as `<pasted_content id=..>`.
- Tool result: list of `{"type":"tool_result","tool_use_id":..,"content":..}`;
  the line also carries `toolUseResult` and `sourceToolAssistantUUID`.
- Not prompts, all `type: "user"`:
  - `origin.kind == "task-notification"` (`<task-notification>` body)
  - `isMeta: true`: skill bodies ("Base directory for this skill: ..."),
    `<local-command-caveat>`, resume nudges, system reminders
  - `isCompactSummary: true`: the summary after `/compact`
  - `<command-name>/foo</command-name>` and `<local-command-stdout>`: slash
    commands typed by the user
  - `[Request interrupted by user]`, `[Request interrupted by user for tool use]`
  - `promptSource: "sdk"` without `origin`: prompts sent by tools such as the
    security reviewer ("Review this change for security vulnerabilities...")

## assistant lines

`message.content` is a list of blocks: `text`, `thinking`, and
`{"type":"tool_use","id":..,"name":..,"input":{..}}`.

Observed `input` keys: `Bash` → `command`, `description`; `Read`/`Write`/`Edit`
→ `file_path`; `Skill` → `skill`; `Agent` → `subagent_type`, `prompt`;
MCP tools are named `mcp__<server>__<tool>`.

Bash commands are usually compound (`cd x && pnpm test`, `S=/tmp/..; cat $S`),
so the first word is mostly `cd` or a variable assignment. The miner skips
`cd`, `export` and `VAR=value` segments and keeps a subcommand for
multiplexer tools (`git commit`, `npm publish`).

## Sub-agents

Sub-agent transcripts live under `<sessionId>/subagents/`; every line has
`isSidechain: true` and `agentId`. Their first `user` line is a prompt written
by Claude, not by the user. The miner ignores sub-agent files and sidechain
lines.

## Compaction

`/compact` writes a `system` line with `compactMetadata`, a `user` line with
`isCompactSummary: true` and `isVisibleInTranscriptOnly: true`, and the
`<command-name>/compact</command-name>` lines. The session id does not change.
