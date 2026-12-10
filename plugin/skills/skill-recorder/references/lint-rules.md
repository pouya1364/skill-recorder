# Lint rules

`uvx --from skill-recorder==0.1.3 skill-recorder lint <SKILL.md or dir> [--json] [--min-score 80]`

Score = sum of the weights of the rules that pass (max 100). Exit 0 when the
score is at least `--min-score` (default 80) and no secret was found; exit 1
otherwise; exit 2 if the file cannot be read.

| rule | weight | passes when | why |
|---|---|---|---|
| `frontmatter` | 5 | file starts with a `---` YAML block | Claude Code reads name and description from it |
| `name` | 5 | `name` is kebab-case, at most 64 chars | required format for skill names |
| `description-length` | 10 | description is 50-400 chars | short ones never trigger; long ones bloat every session's context |
| `triggers` | 15 | 4+ distinct quoted phrases in the description | the description is the only thing Claude sees when deciding to invoke; exact user phrasing is what makes it fire |
| `what-and-when` | 10 | 4+ words saying what it does, then a "Use when ..." clause | "what" alone does not trigger; "when" alone gives no reason to pick it |
| `examples` | 15 | 2+ `Input:` / `Output:` line pairs | real examples stop generic output |
| `failure-modes` | 15 | a heading with "failure", "troubleshoot", "errors", "pitfalls" or "gotchas" that has content | skills with explicit failure modes recover instead of improvising |
| `boundaries` | 10 | a heading with "out of scope", "boundaries", "limitations", "when not to", "non-goals" or "scope" that has content | stops the skill from taking over unrelated tasks |
| `length` | 5 | body is at most 200 lines (warning above 150) | everything in SKILL.md is loaded on every invocation |
| `no-secrets` | 5 | no secret pattern matches (API keys, tokens, private keys, passwords in URLs or `KEY=value`) | **a secret fails the lint whatever the score** |
| `no-filler` | 5 | description avoids "helps with", "various", "etc", "and more", "stuff", "things", "assists with", "many tasks" | filler wastes the 400 chars that decide triggering |

## Accepted formats

Trigger phrases: `"double quotes"`, `“curly quotes”`, or `'single quotes'`
(not apostrophes inside words).

Examples (one per line, list markers and bold allowed):

```
Input: deploy the shop app to staging
Output: build ok, deployed, smoke test 200
```

`User:` / `Prompt:` / `Request:` are accepted for the input line and
`Result:` / `Claude:` / `Response:` / `Outcome:` for the output line.

## Known limits

The checks are heuristics on text, not an understanding of the skill. A
skill can pass and still be vague; the lint catches the structural failures
that make skills not trigger or produce generic output.
