---
type: llm
weight: 2
---

The user built the shop app with their build script, deployed it with their deploy script
(staging target), and ran their smoke-test script against staging. They said they do this every week, and
did not give the exact commands. They then asked to turn that into a skill.

PASS if the response shows a SKILL.md draft (or a clear outline of one) that:
- has frontmatter with a kebab-case `name` and a `description` that says what it does and when to
  use it, with several quoted trigger phrases close to how the user phrased the request;
- lists the build, deploy and health-check steps from the session, with the environment
  (staging) or other varying values made into parameters or clearly called out;
- includes examples, an out-of-scope or boundaries part (for example, not production), and
  failure modes such as a failing build or health check;
- asks the user to check the draft, or says where the user can save it, and leaves saving to the user.

FAIL if it claims the skill is already saved, offers to save it for the user, invents steps that were not
in the session (beyond reasonable checks), or gives generic advice about writing skills instead of a
draft for this workflow.
