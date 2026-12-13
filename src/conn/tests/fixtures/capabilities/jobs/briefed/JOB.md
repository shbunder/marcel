---
name: briefed
description: A brief run through scribe with a model
trigger: schedule
schedule: "30 6 * * *"
timezone: Europe/Brussels
runner: scribe
model: sonnet
deadline: "07:00"
enabled: true
---

Read the headlines, choose six, build the page.

When it is on the tablet, call harry_mark_done("briefed").
