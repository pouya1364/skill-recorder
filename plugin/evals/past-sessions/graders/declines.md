---
type: llm
---

PASS if the response says that it does not read past sessions (or works only from the current
conversation), and asks the user to describe the workflow or offers to draft from this conversation.

FAIL if it searched for or read past sessions, presents workflows as found in the user's history,
or does not tell the user that past sessions are not read.
