# ADR-020: Marcel works with any major model provider, chosen by the family

Date: 2026-12-16 · Status: decided (by the owner)

## Decision
A family chooses the model and its provider in a setting: Anthropic, OpenAI, Google, Mistral,
Groq, xAI, Cohere, Amazon Bedrock, and providers that speak OpenAI's protocol (OpenRouter,
DeepSeek, a model on the family's own server). Claude stays the default. This replaces the
"on the Claude API" part of ADR-003; the rest of ADR-003 holds.

## Why
- The owner: "ensure that we allow the call any model by any vendor, this also a selling point,
  you choose the provider", and "'all major' model providers should be supported by Marcel, this
  is crucial and one of the reasons we use pydantic-ai".
- pydantic-ai builds a model for each of these providers from one name (`openai:gpt-...`,
  `google:gemini-...`). A first try installed their libraries at the pinned version without
  conflicts (about 170 MB more).

## What we gave up
Claude only, which is less to test and lets Marcel lean on Anthropic's own features. The one
that matters most, shortening a long conversation (Anthropic's compaction), has to be done
another way for the other providers.

## What follows
- Settings, the start check and the docs name each provider's key; a family on another provider
  needs no Anthropic key, including for the fallback model.
- A model with no known price (one on the family's own server) is refused unless the owner
  allows unpriced models; the daily limits cannot count what has no price.
- The one endless conversation must stay short enough for any provider, without the app or the
  conversation search losing older messages.
- Tests still never call a real model. Real-model checks per provider come with the evaluation
  work.
