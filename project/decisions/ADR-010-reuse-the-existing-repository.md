# ADR-010: Reuse the existing GitHub repository; archive what is there

Date: 2026-12-12 · Status: proposed (waiting for the owner's go-ahead on the steps)

## Decision
This restart goes into the existing `marcel` repository on GitHub instead of a new one. What
is there today is kept under an `archive/` name and a fresh `main` starts from this scaffold.

## Why
- The owner asked for it: one repository for Marcel, not a third.
- The old work stays reachable for looking things up.

## Open points
- The repository is public. Some research notes describe how the home server and Harry are
  set up. Either the repository becomes private, or those notes stay out of git.
- 71 branches exist. Proposed: keep `main` and `legacy/v2` as `archive/…` branches and tag the
  rest before deleting them, so nothing is lost and the branch list is clean.

## What follows
- CI (`.github/workflows/check.yml`) starts running on the first push.
- Protect the new `main` so nothing merges without the checks passing.
