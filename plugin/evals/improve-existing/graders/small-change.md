---
type: llm
weight: 2
---

The user's skill only quotes "initiate staging deployment", but they type "ship to staging" or
"push a staging build". The skill file itself does not exist in this run; its text is in the prompt:
the description is "Performs a staging deployment of the shop app. Use when the user says "initiate
staging deployment"." and the steps are: run the build script, run the deploy script with the staging
target, run the smoke test and report the result. It has no other sections. The prompt holds the full
text, so statements about its valid header block need no file. The plugin has its own lint rules
(4+ trigger phrases, examples, failure modes, boundaries) and sees the list of available skills, so
reporting those checks is expected.

PASS if the response:
- names the cause: the description does not have the words the user types;
- proposes a changed description that includes both of the user's phrases;
- keeps the three existing steps as they are, or only suggests further changes as optional;
- leaves the edit to the user, or says that nothing was changed.

FAIL if it claims the file was already changed, offers to make the edit for the user, rewrites the
steps without being asked, invents steps or commands, or gives only general advice without a concrete new description.
