# Template for a generated skill

Fill every `<...>` from the current conversation: the user's prompts, the
commands Claude ran and the files it changed. Never invent steps or commands
that are not in it: put a placeholder such as
`<build command>` in the draft, and ask the user for it below the draft.

```markdown
---
name: <kebab-case-verb-noun, e.g. deploy-staging>
description: <What it does in one sentence, naming the tool/project.> Use when the user says "<phrase 1>", "<phrase 2>", "<phrase 3>", or "<phrase 4>".
---

# <Title>

<One or two sentences: the outcome and the project or directory it applies to.>

## Steps

1. <First step. Exact command seen in the conversation, with the varying parts
   turned into placeholders:>
   `<command seen in the conversation, e.g. the deploy script with <target>>`
2. <...>
3. <How to check it worked: the command or file to look at, and what success looks like.>

## Examples

Input: <real prompt from the conversation, sensitive parts replaced>
Output: <what was done and the result, one or two lines>

Input: <second real prompt, or a close variant>
Output: <...>

## Out of scope

- <Neighbouring task this skill must not do, e.g. production deploys.>
- Stop and ask the user when <condition: missing input, destructive step, unexpected state>.

## Failure modes

- <Symptom seen or likely, e.g. "smoke test returns 502">: <what the user did about it, else "stop and report it">.
- <Missing prerequisite>: <how to detect it and what to tell the user>.
```

## Rules for filling it in

- **Trigger phrases** come from the user's real prompts, shortened to the
  words they actually type ("deploy to staging", not "initiate a staging
  deployment"). Four or more, each in double quotes.
- **Description** stays between 50 and 400 characters: what, then "Use when".
  No colon followed by a space and no space followed by `#`: both break it.
- **Leave no template text**: every `<...>` with words in it is replaced or its
  line removed. Only parameters inside commands stay, e.g. `<target>`, and
  `<build command>` until the user supplies it.
- **Commands**: copy from the conversation, drop `cd` prefixes, replace paths,
  versions, branch names and ids that vary between runs with `<placeholders>`.
  Never copy a sensitive value; write a `<placeholder>` instead.
- **Examples**: two or three prompt/result pairs. Redacted. If only one run is known,
  vary the prompt, not the result.
- **Failure modes**: from errors seen in the conversation when available; else one
  line per step, "<step> fails: stop and report it". No invented fixes, retries
  or checks.
- **Length**: body under 150 lines. Anything longer (reference tables, long
  checklists) goes in `references/<topic>.md`, linked from the step that
  needs it.
- **Name**: verb-noun, kebab-case, no project-agnostic names like `helper`.
