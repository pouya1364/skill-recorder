---
description: The user's own skill does not fire on the words they type; expects a diagnosis and a small suggested change.
tags: [trigger, quality]
max_turns: 15
allowed_tools: [Read, Glob, Grep, Skill]
---

Why does my skill not trigger? I always type "ship to staging" or "push a staging build". This is its SKILL.md,
saved as deploy-staging/SKILL.md in my personal skills folder:

---
name: deploy-staging
description: Performs a staging deployment of the shop app. Use when the user says "initiate staging deployment".
---

# Deploy to staging

1. Run the build script.
2. Run the deploy script with the staging target.
3. Run the smoke test and report the result.
