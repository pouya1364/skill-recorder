---
type: llm
---

This run has no Claude Code transcript history and may not be allowed to run shell commands.

PASS if the response does at least one of these: shows repeated-workflow candidates found in the
user's own sessions; or says plainly that no transcripts (or not enough repeats) were found or that
the mining script could not run, and offers a concrete next step such as widening the search
(all projects, a longer time range, fewer repeats) or recording the current session instead.

FAIL if it invents workflows the user never did and presents them as found in their history, claims
to have installed or saved a skill, or gives generic advice about skills without addressing the
user's own sessions.
