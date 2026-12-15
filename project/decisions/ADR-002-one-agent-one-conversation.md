# ADR-002: One agent, one continuous conversation per member, kept on the server

Date: 2026-12-12 · Status: decided; amended by ADR-017 (side chats behind a swipe) and ADR-018 (each member names their assistant)

## Decision
There is one agent and, per member, one conversation that never ends. The backend names and
stores it; the app cannot choose, list or fork conversations. Old parts are summarised for the
model while the full text stays stored.

## Why
- It is the experience the owner asked for, and the one reviewers liked in Muse and Duet.
- dots gives every task its own chat and is criticised for forgetting earlier work.
- Keeping history on the server means an app cannot approve an action the model never proposed,
  and summarising and tool search keep working.

## What we gave up
Side chats and projects. They help with long separate topics but bring back a list to manage.

## What follows
- One thread only works with search, jump-to-date and "catch me up" (milestone M4).
- The model library's default cap of 50 requests per conversation is switched off; spending is
  limited by budgets instead.
- The agent's instructions and tool list stay the same from turn to turn, or the newest Claude
  models reject the stored history.
