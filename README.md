# skill-recorder

Find the workflows you keep repeating in Claude Code and turn them into skills.

![Demo: "what do I keep repeating" finds a repeated staging deploy, drafts deploy-staging/SKILL.md, and lints it 100/100](docs/demo.gif)

<sub>Rendered from skill-recorder's real output on the synthetic test fixtures (`docs/make_demo.py`).</sub>

This repository holds two things:

| Path | What | Published as |
|---|---|---|
| `plugin/` | The Claude Code plugin: skill, references, evals, icon. Markdown and JSON only. | Claude plugin directory, and this repo's marketplace |
| `src/skill_recorder/` | The Python package the skill runs: transcript miner, SKILL.md linter, secret redaction. Stdlib only. | PyPI: `skill-recorder` |

**Using the plugin:** see [plugin/README.md](https://github.com/pouya1364/skill-recorder/blob/main/plugin/README.md) for
privacy and usage.

## Install

The skill needs [uv](https://docs.astral.sh/uv/getting-started/installation/);
it runs this package with `uvx --from skill-recorder==0.1.4 skill-recorder ...`.
The first run fetches the package from PyPI, later runs use uv's cache.

Outside the plugin directory, from GitHub:
`/plugin marketplace add pouya1364/skill-recorder`, then
`/plugin install skill-recorder@skill-recorder`. In the VS Code extension,
run `claude plugin marketplace add pouya1364/skill-recorder` and
`claude plugin install skill-recorder@skill-recorder` in a terminal, then start
a new conversation.

## Command line

```
uvx --from skill-recorder==0.1.4 skill-recorder mine [--all] [--since 60d] [--min-count 3] [--top 10] [--session latest]
uvx --from skill-recorder==0.1.4 skill-recorder lint path/to/SKILL.md [--json] [--min-score 80]
```

`mine` reads `~/.claude/projects/` locally and prints ranked candidates as
JSON; it makes no network calls. Secrets are replaced with `[REDACTED]` in its
output. `lint` scores a SKILL.md 0-100 and exits 1 below `--min-score` or on
any secret.

## Development

```
python3 -m unittest discover -s tests          # unit tests + release guards
PYTHONPATH=src python3 -m skill_recorder lint plugin/skills/skill-recorder
```

`tests/test_package.py` fails if the versions in `pyproject.toml`,
`src/skill_recorder/__init__.py` and every `skill-recorder==` pin under
`plugin/` disagree, if `plugin/.claude-plugin/plugin.json` is behind the
package version (it can be ahead for plugin-only releases), or if `plugin/` gains a file
type the plugin directory rejects (code, `#!` files, package manifests).

Behaviour evals (`plugin/evals/`) check that the skill triggers on "what do I
keep repeating" and "turn this into a skill", stays quiet on unrelated and
near-miss requests, and drafts a complete skill. Each run uses an empty
temporary home directory. They call the model and cost credits:

```
claude plugin eval plugin --runs 1
```

## Release

1. Bump the version in all four places (the guard test lists them). For a
   plugin-only change, bump just `plugin.json` and skip PyPI.
2. Tests pass; build and upload the package to PyPI.
3. Tag `vX.Y.Z` and push; in the plugin directory, check for new commits.

The plugin pins an exact package version, so publish to PyPI before pushing a
plugin version that points at it.

MIT licensed.
