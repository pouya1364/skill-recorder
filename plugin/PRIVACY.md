# Privacy

skill-recorder runs entirely on your computer. The publisher has no server and
receives no data from you or from Claude.

## What it reads

Your Claude Code transcripts in `~/.claude/projects/`: by default only the
current project and the last 60 days, more only when you ask (for example
"all projects"). Transcripts can contain anything you typed or Claude
read, including names, emails and code.

## What it sends

Nothing. The `skill-recorder` package makes no network calls. The only
network access is `uvx` (or `pipx`) downloading the pinned `skill-recorder`
package from PyPI the first time it runs; no transcript content or other
personal data is sent.

## What it writes

Nothing until you approve the exact draft. Then one `SKILL.md` in
`~/.claude/skills/<name>/` or your project's `.claude/skills/<name>/`. It can
contain example prompts from your sessions; tokens, API keys, passwords and
`.env`-style values are replaced with `[REDACTED]`. Redaction is
pattern-based, so read the draft before you approve it.

## Retention

The publisher retains nothing. The skill file you approved stays on your
computer until you delete it.

## Contact

Questions or issues: https://github.com/pouya1364/skill-recorder/issues
