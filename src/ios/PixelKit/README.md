# PixelKit: the design kit

Colours, fonts, spacing and the pieces the screens are drawn with. Brought from the October 2026 app as it was,
minus three pieces that only served screens that were left behind (see [../README.md](../README.md)).
No dependencies.

## Tokens

- **Colours.** `PixelColor` holds the six base colours (cream `#f6efe4`, ink `#2a1d24`, rose `#d87990`,
  deep `#9c3e5a`, teal `#3f6b6a`, gold `#e2a43a`). `PixelTheme.light` and `.dark` give each a role (background,
  card, text, muted, line, accent and so on). These are the October app's colours. They differ from the brand set
  in `project/design/palette.json`; bringing them in line is a later decision.
- **Grid.** `PixelMetrics`: a 2-point grid, 2- and 3-point borders, 2- and 4-point hard shadows, 44-point tap
  targets. `.pixelBox(fill:line:shadow:)` draws a hard-edged box.
- **Type.** `PixelText(text, role:)`. Labels and headings use **Silkscreen**, in capitals, and grow with the
  system text size up to a cap. Body and detail text use **Pixelify Sans** and grow without a cap. Write label
  text in sentence case; VoiceOver reads it as written. `PixelText` keeps every character in pixel style: € in
  body text is drawn in Silkscreen, → ← ✓ ✔ are small pixel pictures, and Silkscreen shows − as - and ĳ as ij.
- **Fonts.** `Sources/PixelKit/Resources/Fonts/`, from Google Fonts (`ofl/silkscreen`, `ofl/pixelifysans`), with
  their SIL Open Font License texts next to them. They register themselves on first use.

## Markdown

`ItemMarkdown.parse` turns Markdown into blocks (headings, paragraphs, lists, quotes, code, tables, rules) and
`MarkdownView` draws them. Marcel's replies use the `.chat` style: the system font, real bold and italic, links in
the text. Safety rules hold everywhere: only an `http` or `https` link with a host is kept, a link opens only when
it is tapped, and HTML is shown as the words it was written with, never run. A table draws at most 200 rows and
counts the rest.

## Chat pieces

`Sources/PixelKit/Chat/`: the chat's look, in the system font (the pixel font only on small labels).

- `ChatPalette`: the chat's light and dark colours. Every text and background pair reaches a contrast of 4.5 to 1.
- `ChatBubble` and `ChatBubbleShape`: your message, with one squared-off corner.
- `ChatCard`, `ChatCardButton`, `ChatTag`, `ChatTimeLine`, `ChatQuote`, `ChatItemPreview`: boxes for special
  messages. The app does not use them yet.
- `ChatComposerField`: the rounded text field with a round send button. `sendEnabled: false` keeps typing
  possible but stops sending (new in this repository, for a reply that is still arriving).
- `ChatHeader`, `chatSurface(_:)`, `ChatSectionTitle`, `ChatBadge`, `ChatPillButton`, `TrackerButton`: pieces for
  screens other than the chat. The app does not use them yet.
- `BowTiling`: the faint pattern behind the chat and the welcome screen.

## Components

`ProjectChip` (five tones; `MarkdownView` uses its colours), `StateBadge`, `HeartsHeader`, `PixelGlyph`.
`PixelGallery` shows them on one screen.

## Accessibility

- Every piece reads as plain words; symbols drawn as pixel pictures are hidden from VoiceOver.
- Every text and background pair is listed in `PixelTheme.textPairs` and must reach 4.5 to 1 in both themes.
- At the largest text sizes, cards stack their lines instead of squeezing them side by side.

## Tests

Run with `make test-PixelKit` from `src/ios`.

- `ComponentSnapshotTests`, `ChatScreensTests`: each piece in light, dark and the largest text size, compared
  pixel by pixel with the PNGs in `Tests/PixelKitTests/__Snapshots__/`.
- The PNGs belong to one simulator version (iOS 26.4.1, written in `__Snapshots__/runtime.txt`). On another
  version the tests stop and say to record again, because text is drawn slightly differently per version.
- After a deliberate change to how something looks: `make record-PixelKit`, **look at the new PNGs**, commit them.
  A failing run leaves its picture in `src/ios/.build/pixelkit-snapshot-failures/`.
- `AccessibilityAuditTests`: shows the gallery in a real window and checks what VoiceOver would get: labels in
  plain words, buttons at least 44 by 44 points, nothing clipped, headers marked, body text that grows.
- `ContrastTests`, `TypeAndMotionTests`, `GlyphCoverageTests`, `MarkdownTests`: contrast numbers, fonts and their
  licences, text sizes, which characters the fonts cover, and the Markdown rules above.
