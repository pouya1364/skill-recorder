# Lint rules

Score = sum of the weights of the rules that pass (max 100). A draft passes
at 80 or more, and fails whatever the score if anything sensitive is in it.
Report each rule as PASS or FAIL with its weight, and for each FAIL the fix.
Take 25 points off if template text is left in (see "Unfilled text" below).

| rule | weight | passes when | why |
|---|---|---|---|
| `frontmatter` | 5 | file starts with a `---` YAML block, and name and description are valid YAML (see below) | Claude Code reads name and description from it |
| `name` | 5 | `name` is kebab-case, at most 64 chars | required format for skill names |
| `description-length` | 10 | description is 50-400 chars | short ones never trigger; long ones bloat every session's context |
| `triggers` | 15 | 4+ distinct quoted phrases in the description | the description is the only thing Claude sees when deciding to invoke; exact user phrasing is what makes it fire |
| `what-and-when` | 10 | 4+ words saying what it does, then a "Use when ..." clause | "what" alone does not trigger; "when" alone gives no reason to pick it |
| `examples` | 15 | 2+ `Input:` / `Output:` line pairs | real examples stop generic output |
| `failure-modes` | 15 | a heading with "failure", "troubleshoot", "errors", "pitfalls" or "gotchas" that has content | skills with explicit failure modes recover instead of improvising |
| `boundaries` | 10 | a heading with "out of scope", "boundaries", "limitations", "when not to", "non-goals" or "scope" that has content | stops the skill from taking over unrelated tasks |
| `length` | 5 | body is at most 200 lines (warning above 150) | everything in SKILL.md is loaded on every invocation |
| `no-secrets` | 5 | nothing sensitive: no private values, nothing that grants access, no personal data | **a sensitive value fails the lint whatever the score** |
| `no-filler` | 5 | description avoids "helps with", "various", "etc", "and more", "stuff", "things", "assists with", "many tasks" | filler wastes the 400 chars that decide triggering |

The document title and `# comments` inside code blocks do not count as headings
for `failure-modes` and `boundaries`. Placeholders such as `YOUR_VALUE`, `<value>`
or `[REDACTED]` do not count as sensitive.

## Valid YAML

A `name` or `description` on one line without quotes around the whole value fails when it:

- contains a colon followed by a space (`Deploys: builds the app`);
- contains a space followed by `#`, which cuts off the rest;
- starts with one of ``[ { & * ! % @ ` ``.

Fix: reword it, or put the value in a `>` block on the lines below.

## Unfilled text

Template text such as `<describe the step>` or `<...>` outside code costs 25
points, so the draft fails. Replace it with real content. Parameters are fine
when they are one word (`<target>`) or inside a code block or `inline code`: a
command still to be supplied, such as `<build command>`, costs no points. It only
means the skill is not ready to use yet.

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
