# ADR-010: Reuse the existing GitHub repository; archive what is there

Date: 2026-12-12 · Status: decided (by the owner) and carried out

## Decision
This restart lives in the existing `marcel` repository on GitHub instead of a new one. What
was there is kept under `archive/` names, and a fresh `main` starts from the new scaffold.

## Why
- The owner asked for it: one repository for Marcel, not a third.
- The old work stays reachable for looking things up.

## What was done on 2026-12-12
- The old `main` (the October 2026 attempt) is now the branch `archive/v3-main`.
- The old `legacy/v2` (the spring 2026 attempt) is now the branch `archive/v2`.
- Each of the other 69 branches became a tag `archive/<old branch name>` on the same commit,
  checked one by one, and the branch was then removed. To look at one:
  `git fetch origin tag archive/story/S-02.5` and check it out.
- The new `main` holds this scaffold and is the default branch. No history was overwritten
  and nothing was force-pushed.

## What we gave up
A new, empty repository: cleaner history, but one more place to remember, and the old work
would drift out of sight.

## What follows
- The repository is public. Two research notes that describe how the owner's home server is
  set up are kept out of git (see `.gitignore`). Keep server addresses, tokens and the like
  out of anything committed here.
- CI (`.github/workflows/check.yml`) runs on every push.
- Still to do by the owner: protect `main` on GitHub so nothing merges unless CI passes.
