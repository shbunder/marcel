# ADR-007: A native iPhone app, chat first, reusing the earlier design kit

Date: 2026-12-12 · Status: decided. The two open points below were answered on 2026-12-13 in
[ADR-015](ADR-015-the-look-of-the-app.md): one button and a sheet, and colours that follow the avatar.

## Decision
The app is native SwiftUI. Opening it opens the conversation. There is no tab bar: one button
opens a sheet with Today, Activity, Memory, Connections, Family and Settings. The design kit,
avatar, and the Chat, Welcome, Settings and Notebook screens come from the October 2026 app.
Its Quests, Map and Items screens are left behind.

## Why
- 42,000 lines of working SwiftUI exist. Its own decision record already chose a plain chat look.
- A native app gets Live Activities, widgets, the Action button and the system sign-in sheet.
- One thread plus a few fixed places is what the research found works.

## What we gave up
A web view around a web app: one codebase for more platforms, but weaker on exactly the
iPhone features that make an assistant feel present.

## Open points
1. **Navigation:** one button and a sheet (proposed), or a tab bar?
2. **Colours:** three sets disagree today. Proposed: the brand palette in
   `project/design/palette.json` wins, and the chat tints are re-derived from it.

## What follows
- The app must be rewired from the old backend's format to AG-UI.
- Milestone M1 is accepted on the owner's real iPhone, which needs a signing team set up.
