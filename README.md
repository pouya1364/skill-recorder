# skill-recorder

Find the workflows you keep repeating in Claude Code and turn them into skills.

![Demo of the command-line tool: mine finds a repeated staging deploy, and lint scores deploy-staging/SKILL.md 100/100](docs/demo.gif)

<sub>The command-line tool. Rendered from its real output on the synthetic test fixtures (`docs/make_demo.py`).</sub>

This repository holds two things:

| Path | What | Published as |
|---|---|---|
| `plugin/` | The Claude Code plugin: turns the work in the current conversation into a skill draft, or suggests changes to a skill you paste in. Markdown and JSON only; it runs no code, reads no past sessions and writes no files. | Claude plugin directory, and this repo's marketplace |
| `src/skill_recorder/` | Command-line tool that finds the workflows you repeat across past sessions, lints SKILL.md files and redacts secrets. Stdlib only. Separate from the plugin, which does not use it. | PyPI: `skill-recorder` |

**Using the plugin:** see [plugin/README.md](https://github.com/pouya1364/skill-recorder/blob/main/plugin/README.md) for
privacy and usage.

## Install

The plugin needs nothing else. Outside the plugin directory, from GitHub:
`/plugin marketplace add pouya1364/skill-recorder`, then
`/plugin install skill-recorder@skill-recorder`. In the VS Code extension,
run `claude plugin marketplace add pouya1364/skill-recorder` and
`claude plugin install skill-recorder@skill-recorder` in a terminal, then start
a new conversation.

## Command line

To find what you keep repeating across past sessions, use this tool; the plugin
does not read them.

Needs [uv](https://docs.astral.sh/uv/getting-started/installation/), or install
`skill-recorder` from PyPI with pip.

```
uvx --from skill-recorder==0.1.6 skill-recorder mine [--all] [--since 60d] [--min-count 3] [--top 10] [--session latest] [--table]
uvx --from skill-recorder==0.1.6 skill-recorder lint path/to/SKILL.md... [--json] [--min-score 80]
```

`mine` reads `~/.claude/projects/` (or `$CLAUDE_CONFIG_DIR/projects/`) locally
and prints ranked candidates as JSON, or as a table with `--table`; it makes no network calls. Each candidate
lists `existing_skills` that may already cover it (personal, project or plugin,
with the path). `"match": "words"` means your prompts contain the skill's name
or a trigger phrase; `"commands"` is weaker: the skill mentions most of the same
commands. `slash_commands` counts the custom commands you run. Known secret
formats are replaced with `[REDACTED]`; check the output before you share it.
`lint` scores a SKILL.md 0-100 and exits 1 below `--min-score` or on any secret.
Give it several paths or a folder of skills (`lint ~/.claude/skills`) to check them
all; it also warns about missing files and trigger phrases that two skills share.

## Development

```
python3 -m unittest discover -s tests          # unit tests + release guards
PYTHONPATH=src python3 -m skill_recorder lint plugin/skills/skill-recorder
```

`tests/test_package.py` fails if the versions in `pyproject.toml` and
`src/skill_recorder/__init__.py` disagree, if `plugin/.claude-plugin/plugin.json`
is behind the package version, if `plugin/` gains a file type the plugin
directory rejects (code, `#!` files, package manifests), or if any file in
`plugin/` has text the directory's word check flags: commands, package
manager names, install wording, web addresses outside `plugin.json` link
fields, names of those fields, settings, credential, hook or agent words. It
also fails if the plugin's text goes back to reading transcripts or skills
folders, or to telling the user to save a file.
Run it before every commit that touches `plugin/`.

Behaviour evals (`plugin/evals/`) check that the skill triggers on "turn
this into a skill", stays quiet on unrelated and near-miss requests, declines to
search past sessions, drafts a complete skill, and suggests a small change to a
pasted one. Each run uses an empty
temporary home directory. They call the model and cost
credits. The default judge is unreliable on the longer graders, so use a stronger one:

```
claude plugin eval plugin --runs 1 --judge-model sonnet
```

## Release

- Plugin: bump `plugin/.claude-plugin/plugin.json`, tests pass, tag
  `vX.Y.Z`, push, then submit that version in the plugin directory.
- Package (only when `src/` changes): bump `pyproject.toml` and
  `src/skill_recorder/__init__.py`, tests pass, build and upload to PyPI.

MIT licensed.
