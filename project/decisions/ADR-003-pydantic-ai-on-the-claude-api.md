# ADR-003: The agent is built with pydantic-ai and its harness, on the Claude API

Date: 2026-12-12 · Status: decided (by the owner); the provider part replaced by ADR-020

## Decision
The agent uses pydantic-ai 2.81.0 with pydantic-ai-harness 0.81.0, calling the Claude API with
the family's own key. Default model: Claude Opus 5.5, with Claude Opus 4.8 as the fallback when
the main model refuses or is unavailable. Both are settings.

## Why
- The harness already provides what Marcel needs: memory per user, conversation storage,
  summarising, spending limits, approvals, a per-user token for the gateway, AG-UI streaming.
- The spring 2026 attempt used the same library and got one conversation per user working.
- The October 2026 attempt drove the Claude Code program instead, and an overnight update broke it.

## What we gave up
Anthropic's hosted agents, which would run the loop for us but keep conversations on
Anthropic's side; and writing our own loop, which is more code to own.

## What follows
- The library releases every two to three days and renames things. Versions are pinned exactly
  and upgraded on purpose. The harness version decides the pydantic-ai version.
- Cheaper models (Sonnet, Haiku) are a setting away if cost matters more than quality.
- Tests never call a real model; a separate small set of real-model checks comes later.
