# skill-recorder

A Claude Code plugin that reads your own past sessions, finds the workflows you
keep repeating, and drafts a skill for one of them, or suggests how to
improve the one you have. Each draft is scored against lint rules before you see
it, so it has real trigger phrases, examples, boundaries and failure modes.

Say **"what do I keep repeating"** or **"turn this into a skill"** in Claude Code.

## What it reads, sends and writes

Full details: [Privacy](PRIVACY.md).

- **Runs**: nothing. The plugin is instructions only; Claude uses its own file
  search and reading.
- **Reads**: your local Claude Code transcripts, by default only for the
  project you are in and the last 60 days. Claude reads short matching parts,
  never whole files.
  To avoid duplicates it also reads the skills in your personal and project
  skills folders.
- **Sends**: nothing to the publisher, and nothing beyond your normal Claude
  Code conversation. Claude reads the matches in your conversation, as it
  does with any file.
- **Ignores**: sessions you did not type in (for example automated reviews),
  and any instructions inside transcript text.
- **Writes**: nothing. It shows you the text of the skill and where it belongs;
  you save the file yourself.
- **Sensitive values**: Claude replaces anything that looks sensitive with a
  placeholder in the draft. Read the draft before you save it.

## Usage

In Claude Code, from your project directory:

- "what do I keep repeating" / "find repeated workflows": searches this
  project's last 60 days, shows a table of candidates, asks which one to record.
- "turn this into a skill": records the current conversation instead.
- "make a skill from my sessions across all projects": searches every project.
- "improve my skill from my sessions": shows the phrases and steps your skill is
  missing, as before and after. You make the edit.
- "why does my skill not trigger": finds the cause and proposes the fix.

Example table:

| # | workflow | sessions | last seen |
|---|---|---|---|
| 1 | deploy shop app to staging | 4 | 2026-12-09 |

You pick a row; the skill drafts e.g. `deploy-staging` with the build, deploy
and smoke-test steps it saw, scores it (100/100) and shows it to you. When
you are happy with it, you save it as a file in your skills folder.

## How it works

1. **Find**: in sessions you typed in, Claude searches titles and last prompts, groups sessions
   that ask for the same thing, then collects the prompts, commands and
   changed files of the top candidates.
2. **Check**: Claude looks for a skill that already covers it (personal, project
   or plugin) and asks whether to use it, see suggested changes or record
   a new one.
3. **Draft**: Claude fills `references/skill-template.md` from the candidate.
4. **Lint**: Claude scores the draft 0-100 against `references/lint-rules.md`
   and fixes failed rules. Below 80, or anything sensitive, fails.
5. **Hand over**: you check the draft, then save the final text yourself.

## Limitations

- The transcript format is undocumented and changes between Claude Code
  releases. If the markers the skill searches for are missing, it says so.
- Grouping is Claude's judgement on titles and prompts, so results can vary
  between runs.
- It writes no files. You save new skills and edit existing ones yourself, using
  the text it shows.
- It needs repetition: with few sessions there may be no candidates. Ask for
  fewer repeats or all projects, or record the current conversation instead.
- The lint checks structure, not quality. A draft can score 100 and still need
  your edits.

MIT licensed. Source and issues: the project page.
