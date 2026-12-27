# skill-recorder

A Claude Code plugin that turns the work in your current conversation into a
skill draft, or suggests how to improve a skill you paste in. Each draft is
scored against lint rules before you see it, so it has real trigger phrases,
examples, boundaries and failure modes.

Say **"turn this into a skill"** in Claude Code after doing something you do often.

## What it reads, sends and writes

Full details: [Privacy](PRIVACY.md).

- **Runs**: nothing. The plugin is instructions only.
- **Reads**: the conversation you are in, and the plugin's own two reference
  files. It does not read past sessions, other conversations, memory or your files.
- **Sends**: nothing to the publisher, and nothing beyond your normal Claude
  Code conversation.
- **Writes**: nothing. It shows you text, and what you do with it is up to you.
- **Sensitive values**: Claude replaces anything that looks sensitive with a
  placeholder in the draft. Check the draft before you use it.

## Usage

- "turn this into a skill": drafts a skill from the current conversation.
- "record a skill": the same; describe the workflow if you have not done it yet.
- "improve this skill" with the skill's text pasted in: shows the phrases and
  steps it is missing, as before and after.
- "why does my skill not trigger" with the skill's text and the words you type:
  finds the cause and proposes the fix.

Example: you build the shop app, deploy it to staging and run the smoke test,
then say "turn this into a skill". You get a `deploy-staging` draft with those
three steps, your own words as trigger phrases, and its score (100/100).

## How it works

1. **Draft**: Claude fills `references/skill-template.md` from the prompts and
   steps in the conversation. Missing commands become placeholders, and it asks
   you about them.
2. **Lint**: Claude scores the draft 0-100 against `references/lint-rules.md`
   and fixes failed rules. Below 80, or anything sensitive, fails.
3. **Final text**: when you are happy with the draft, it shows the finished text.

## Limitations

- It knows only what is in the current conversation. It cannot find workflows
  from earlier sessions; describe them instead.
- It writes no files and changes none of your skills.
- The lint checks structure, not quality. A draft can score 100 and still need
  your edits.

## Troubleshooting

- **It does not start**: use one of the phrases above, or name skill-recorder.
- **The draft has placeholders**: give Claude the commands it asks for.
- **The draft misses a step**: say which one, and it drafts again.

MIT licensed. Source and issues: the project page.
