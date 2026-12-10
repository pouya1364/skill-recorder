# skill-recorder

A Claude Code plugin that reads your own past sessions, finds the workflows you
keep repeating, and drafts a skill for one of them. Each draft is linted
before you see it, so it has real trigger phrases, examples, boundaries and
failure modes.

Say **"what do I keep repeating"** or **"turn this into a skill"** in Claude Code.

## Requirements

[uv](https://docs.astral.sh/uv/getting-started/installation/) (for `uvx`). The
skill runs the open-source
[`skill-recorder`](https://github.com/pouya1364/skill-recorder) Python package
at a pinned version: `uvx --from skill-recorder==0.1.3 skill-recorder ...`.
The first run downloads that package from PyPI; after that it runs from uv's
cache. If you use pipx instead, the skill can run
`pipx run --spec skill-recorder==0.1.3 skill-recorder ...`.

## What it runs, reads and sends

Full details: [Privacy](PRIVACY.md).

- **Runs**: `skill-recorder mine` (lists repeated workflows as JSON) and
  `skill-recorder lint` (scores a SKILL.md draft), both through `uvx`. The
  package uses only the Python standard library.
- **Reads**: your Claude Code transcripts in `~/.claude/projects/`, by default
  only for the project you are in and the last 60 days.
- **Sends**: nothing. The package makes no network calls; the only download is
  uv fetching the pinned package itself. Transcript text never leaves your machine.
- **Writes**: nothing until you approve the exact draft. Then one
  `SKILL.md` in `~/.claude/skills/<name>/` or your project's `.claude/skills/<name>/`.
- **Secrets**: tokens, API keys, passwords and `.env`-style values are replaced
  with `[REDACTED]` in everything the miner prints. Redaction is pattern-based,
  so it can miss an unusual secret: read the draft before you save it.

## Usage

In Claude Code, from your project directory:

- "what do I keep repeating" / "find repeated workflows": mines this project's
  last 60 days, shows a table of candidates, asks which one to record.
- "turn this into a skill": records the current session instead.
- "make a skill from my sessions across all projects": mines every project.

Example table:

| # | title_guess | count | sessions | last_seen |
|---|---|---|---|---|
| c1 | deploy shop app staging | 4 | 4 | 2026-12-09 |

You pick a row; the skill drafts e.g. `deploy-staging` with the build, deploy
and smoke-test steps it saw, lints it (100/100), shows it to you, and saves it
only after you approve.

## How it works

1. **Mine**: extracts the prompts you typed (dropping tool results,
   hook-injected context, slash commands and sub-agent prompts), clusters
   similar prompts by word overlap, and finds tool-call sequences repeated
   across sessions. Candidates are ranked by count, steps and recency; generic
   ones ("fix bug") are pushed down.
2. **Draft**: Claude fills `references/skill-template.md` from the candidate.
3. **Lint**: scores the draft 0-100 against `references/lint-rules.md` and
   prints a fix for each failed rule. Below 80, or any secret, fails.
4. **Approve**: you read the draft; only then is it saved.

## Limitations

- The transcript format is undocumented and changes between Claude Code
  releases. The miner skips what it does not recognise and warns when it finds
  no prompts at all.
- Clustering is word overlap, so the same request worded very differently ends
  up in separate clusters, and stop words are English only.
- It needs repetition: with few sessions there may be no candidates. Ask for
  fewer repeats or all projects, or record the current session instead.
- Work done inside sub-agents does not show up in tool sequences.
- The lint checks structure, not quality. A draft can score 100 and still need
  your edits.

## Install outside the directory

From GitHub: `/plugin marketplace add pouya1364/skill-recorder`, then
`/plugin install skill-recorder@skill-recorder`. In the VS Code extension,
run `claude plugin marketplace add pouya1364/skill-recorder` and
`claude plugin install skill-recorder@skill-recorder` in a terminal, then start
a new conversation.

MIT licensed. Source and issues: https://github.com/pouya1364/skill-recorder
