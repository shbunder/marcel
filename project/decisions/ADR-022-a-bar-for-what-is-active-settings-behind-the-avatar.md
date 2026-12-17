# ADR-022: A bar under the chat for what is active; Marcel's settings behind the avatar; a calmer Marcel

Date: 2026-12-17 · Status: decided by the owner, on wireframes. Not built. Replaces three points of
[ADR-015](ADR-015-the-look-of-the-app.md): "there is no tab bar", "the avatar opens a sheet with the places", and
the colour rule, which is now a guideline.

## Decision
- **A bar under the chat holds what is active:** the main conversation, the side chats, and Marcel's work: what
  it is doing now, its browser included, and what it made (documents, charts, pictures). Not settings. (The
  browser's place added by the owner the same day: under the bar, not behind the avatar.)
- **The avatar opens "Your Marcel":** its name, look and tone, then Skills, Jobs, Soul, Memory and Connections.
  This is where a member sets Marcel up and sees what it does on its own.
- **Marcel is calmer.** It works in the background only on what a member asked for, and every such piece of work
  is a job the member can see and cancel. No feed and no stream of suggestions.
- **The avatar's colours are a guideline.** The second colour is normally the main colour's opposite; a member
  who explicitly asks for another colour ("with a yellow bow") gets it.

## Why
- The owner tried Meta's Muse (2026-12-17) and liked its bar under the chat and the page behind its avatar,
  with the soul and memory to read and edit.
- The owner split the two by purpose: "underneath the chat is more for active stuff, not configuring".
- What reviewers dislike most in Muse includes too many notifications and doing things nobody asked for
  (`project/research/muse-features-2026-12-17.md`). The owner: "Marcel should be calmer. It does things in the
  background, but most you need to ask for and become clear transparent tasks."
- The owner: the colour rule "is a guideline that can be broken by the user if explicitly requested".

## What we gave up
ADR-015's single button with a sheet: the quietest screen, with nothing below the composer. The bar costs about
60 points of height, always on screen.

## What follows
- The wireframes "Idea: better than Muse" and "Idea: ask for any avatar" show the bar and the page; the bar's
  places and the page's order follow this decision, not the first drawing.
- The sheet behind the avatar (APP-SHEET) is replaced by the "Your Marcel" page.
- Side chats move from "pull up past the end" (ADR-017) to the bar, or both: open, for the owner to confirm.
- Free colours can make a button hard to read. The app must keep the button's text readable whatever the colours
  (dark or light text, whichever passes).
  The Review session measured that this cannot be promised: on a mid colour neither text reaches 4.5:1 (4 of the
  trial's 10 colours), and a very light main colour makes the bubble vanish. Its proposal, open for the owner: a
  member's wish changes the hue only; lightness and intensity stay the app's own steps.
- Board rows: REACT-1, PROFILE-1, SOUL-1, MEM-UI, MEM-IMPORT, SKILLS-1, BAR-1, the AVATAR rows, FIRST-2, APP-4c.
