---
name: skill-recorder
description: Mines the user's local Claude Code transcripts for workflows they repeat and drafts a linted SKILL.md from one. Use when the user says "record a skill", "turn this into a skill", "what do I keep repeating", "find repeated workflows", or "make a skill from my sessions". Runs locally; never saves a skill without approval.
---

# Skill recorder

Finds what the user keeps asking Claude to do, then turns one of those
workflows into a skill that triggers on their real phrasing. Mining and lint
run locally through the open-source `skill-recorder` package at the pinned
version below; transcript text is never sent anywhere.

`<skill-dir>` below is the base directory shown when this skill loads.

## Steps

1. **Mine.** From the user's project directory run:

   ```
   uvx --from skill-recorder==0.1.4 skill-recorder mine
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
   uvx --from skill-recorder==0.1.4 skill-recorder lint <draft-dir>/SKILL.md
   ```

   Apply the fix printed for each `FAIL` line and re-run until it prints
   `PASS`. After three rounds, show the remaining failures to the user.
   Rule details: `<skill-dir>/references/lint-rules.md`.

4. **Approve.** Show the full draft and the final score. Ask where it goes:
   the user's personal skills folder (all projects) or this project's skills
   folder. Write it only after the user approves this exact text. If a skill
   with that name exists, ask before overwriting.

5. **Check it triggers.** Tell the user to start a fresh session and type one
   of the trigger phrases; offer to adjust the description if it does not fire.

## Examples

Input: what do I keep repeating in this project?
Output: table of 4 candidates, top one "deploy shop staging" (5 runs, 4 sessions, last seen 2026-12-08); user picks 1; draft `deploy-staging` lints 100/100 and is saved to the project's skills folder after approval.

Input: turn this into a skill
Output: mined `--session latest`, drafted `release-package` from this session's 3 prompts and its version bump, tag and publish steps, lint 90/100, shown for approval, not yet saved.

## Out of scope

- Changing or deleting existing skills other than the approved draft.
- Reading transcripts of other users or other machines, or uploading them.
- Workflows that need judgement the sessions do not show (for example
  "decide the architecture"): say the candidate is too vague to record.
- Stop and ask when the candidate mixes two unrelated tasks, or when a step
  in it is destructive (deleting files, force push, production deploy).

## Failure modes

- **uv is missing** (`uvx` not found): tell the user this skill needs uv, as
  described in the plugin README, and stop.
- **No transcripts found** (exit 2, `error` set): the project has no saved
  sessions. Re-run with `--all` or `--since 0`, or `--root <dir>` if
  transcripts live elsewhere.
- **Format changed** (warning "no prompts were recognised"): Claude Code
  changed its transcript layout. Tell the user the miner needs an update.
- **Too few repeats** (warning, empty `candidates`): suggest
  `--min-count 2`, `--threshold 0.3` (looser prompt matching), `--all`, or
  recording the current session with `--session latest`.
- **Candidate too generic** (`"generic": true`, titles like "fix bug"):
  say so and suggest a more specific candidate; generic skills never trigger well.
- **Sensitive values in examples** (`[REDACTED]` in output, or a lint
  failure for one): write a `<placeholder>` in the draft. Never put the real
  value back.
- **Draft keeps failing lint**: usually too few real trigger phrases. Ask the
  user how they would phrase the request and quote those words.
