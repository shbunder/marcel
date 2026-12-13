---
name: twofold
description: Has a runner and Python of its own
trigger: schedule
schedule: "30 6 * * *"
timezone: Europe/Brussels
runner: scribe
deadline: "07:00"
enabled: true
---

Read the headlines, choose six, build the page.

When it is on the tablet, call harry_mark_done("twofold").
