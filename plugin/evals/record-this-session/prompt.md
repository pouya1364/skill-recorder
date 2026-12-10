---
description: The user describes a staging deploy they just did and asks to turn it into a skill.
tags: [trigger, quality]
max_turns: 20
allowed_tools: [Read, Glob, Grep, Skill]
---

In this session I deployed the shop app to staging. I ran `npm run build`, then
`./scripts/deploy.sh staging`, then `./scripts/smoke.sh staging`, and the smoke test passed.
I do this every week. Turn this into a skill.
