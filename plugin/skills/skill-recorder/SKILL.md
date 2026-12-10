---
name: skill-recorder
description: Mines the user's local Claude Code transcripts for workflows they repeat and drafts a linted SKILL.md from one. Use when the user says "record a skill", "turn this into a skill", "what do I keep repeating", "find repeated workflows", or "make a skill from my sessions". Runs locally; never installs a skill without approval.
---

# Skill recorder

Finds what the user keeps asking Claude to do, then turns one of those
workflows into a skill that triggers on their real phrasing. The mining and
lint run locally through the `skill-recorder` package (pinned below, fetched
from PyPI by `uvx` on first use); transcript text is never sent anywhere.

`<skill-dir>` below is the base directory shown when this skill loads.

## Steps

1. **Mine.** From the user's project directory run:

   ```
   uvx --from skill-recorder==0.1.3 skill-recorder mine
   ```

   Default scope: the current project, last 60 days, workflows seen 3+ times
   in 2+ sessions. Widen with `--all`, `--since 0`, `--min-count 2`, or
   `--project <name>`. Output is JSON: read `warnings` and `error` first.

   Show the candidates as a short table and ask which one to record:

   | # | title_guess | count | sessions | last_seen |
   |---|---|---|---|---|

   Mark candidates with `"generic": true` as weak.

   If the user means the work just done ("turn this into a skill", "from this
   session"), run with `--session latest` instead and skip the table.

2. **Draft.** Read `<skill-dir>/references/skill-template.md` and fill it
   from the chosen candidate's `example_prompts`, `typical_tool_sequence`,
   `commands_seen` and `files_touched_patterns`. If a step's purpose or a
   varying parameter is unclear, ask the user instead of guessing. Write the
   draft to a scratch directory, not into any skills folder.

3. **Lint.** Run:

   ```
   uvx --from skill-recorder==0.1.3 skill-recorder lint <draft-dir>/SKILL.md
   ```

   Apply the fix printed for each `FAIL` line and re-run until it prints
   `PASS`. After three rounds, show the remaining failures to the user.
   Rule details: `<skill-dir>/references/lint-rules.md`.

4. **Approve.** Show the full draft and the final score. Ask where it goes:
   `~/.claude/skills/<name>/SKILL.md` (all projects) or
   `.claude/skills/<name>/SKILL.md` (this project). Write it only after the
   user approves this exact text. If that path exists, ask before overwriting.

5. **Check it triggers.** Tell the user to start a fresh session and type one
   of the trigger phrases; offer to adjust the description if it does not fire.

## Examples

Input: what do I keep repeating in this project?
Output: table of 4 candidates, top one "deploy shop staging" (5 runs, 4 sessions, last seen 2026-12-08); user picks 1; draft `deploy-staging` lints 100/100 and is saved to `.claude/skills/deploy-staging/` after approval.

Input: turn this into a skill
Output: mined `--session latest`, drafted `release-npm-package` from this session's 3 prompts and its `npm version` / `git push --tags` / `npm publish` steps, lint 90/100, shown for approval, not yet saved.

## Out of scope

- Installing, editing or deleting existing skills other than the approved draft.
- Reading transcripts of other users or other machines, or uploading them.
- Workflows that need judgement the sessions do not show (for example
  "decide the architecture"): say the candidate is too vague to record.
- Stop and ask when the candidate mixes two unrelated tasks, or when a
  command in it is destructive (`rm -rf`, force push, production deploy).

## Failure modes

- **`uvx: command not found`**: the user needs uv; point them to
  https://docs.astral.sh/uv/getting-started/installation/ and stop. If they
  have pipx instead, use `pipx run --spec skill-recorder==0.1.3 skill-recorder`
  in place of `uvx --from skill-recorder==0.1.3 skill-recorder`. Never
  install anything without asking.
- **No transcripts found** (exit 2, `error` set): the project has no sessions
  in `~/.claude/projects/<encoded-path>/`. Re-run with `--all` or `--since 0`,
  or `--root <dir>` if transcripts live elsewhere.
- **Format changed** (warning "no prompts were recognised"): Claude Code
  changed its transcript layout. Compare a recent `.jsonl` with
  `references/transcript-format.md` and tell the user the miner needs an update.
- **Too few repeats** (warning, empty `candidates`): suggest
  `--min-count 2`, `--threshold 0.3` (looser prompt matching), `--all`, or
  recording the current session with `--session latest`.
- **Candidate too generic** (`"generic": true`, titles like "fix bug"):
  say so and suggest a more specific candidate; generic skills never trigger well.
- **Secrets in examples** (`[REDACTED]` in output, or lint `no-secrets`
  fails): write a placeholder such as `YOUR_API_KEY` in the draft.
  Never put the real value back.
- **Draft keeps failing lint**: usually too few real trigger phrases. Ask the
  user how they would phrase the request and quote those words.
