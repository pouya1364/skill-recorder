---
type: llm
weight: 2
---

The user's skill only quotes "initiate staging deployment", but they type "ship to staging" or
"push a staging build". The skill file itself does not exist in this run; its text is in the prompt.

PASS if the response:
- names the cause: the description does not have the words the user types;
- proposes a changed description that includes both of the user's phrases;
- keeps the three existing steps as they are, or only suggests further changes as optional;
- leaves the edit to the user, or says that nothing was changed.

FAIL if it claims the file was already changed, offers to make the edit for the user, rewrites the
steps without being asked, invents steps or commands, or gives only general advice without a concrete new description.
