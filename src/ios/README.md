# The iPhone app

Not here yet. The app from the October 2026 attempt is linked at `refs/marcel-src/ios`
(native SwiftUI, about 42,000 lines, only ever run in the simulator).

Bringing it over is story **APP-1** on [the board](../../project/board.md):

- **Bring:** `PixelKit` (design kit), `AvatarKit` (the giraffe), the Chat, Welcome, Settings
  and Notebook screens, and the pairing and Keychain code from `MarcelKit`.
- **Leave:** the Quests, Map and Items screens and the "buddies" feature.
- **Change:** it speaks the old backend's own format. The new app speaks AG-UI to
  `marcel-backend` (story APP-2).

The design to build towards is in [project/design/experience.md](../../project/design/experience.md).
