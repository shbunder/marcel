---
name: scribe
description: Runs a brief by writing down what it was handed
expires: never
enabled: true
---

A stand-in runner. Each call is one JSON line in `calls.jsonl` beside it, so a test can read
back exactly what the scheduler handed over. A `fail.txt` beside it makes the next call raise
with the file's text, the way a session that could not run does.
