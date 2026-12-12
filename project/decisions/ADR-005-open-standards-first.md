# ADR-005: Open standards first

Date: 2026-12-12 · Status: decided (by the owner)

## Decision
Where an open standard exists, Marcel uses it:
AG-UI for the conversation between app and backend; A2UI for cards and other dynamic
elements; MCP for connections; OAuth for signing in to services; OpenTelemetry for tracing.

## Why
- Each side can be replaced or tested on its own. The backend's tests already speak AG-UI.
- A2UI 1.0 (November 2026) draws cards natively in SwiftUI from a fixed catalogue, and AG-UI can carry it.
- The October 2026 attempt had its own REST and WebSocket format; none of it carries over.

## What we gave up
A home-made format tuned exactly to our screens. Quicker for the first screen, a cost ever after.

## What follows
- The app needs an AG-UI client in Swift. Whether a ready-made one exists is not yet confirmed;
  the format is plain HTTPS with server-sent events and JSON, so a small one can be written.
- Cards are limited to a fixed catalogue the app knows how to draw.
