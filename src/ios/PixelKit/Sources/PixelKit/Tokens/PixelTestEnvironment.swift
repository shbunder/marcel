import SwiftUI

// Settings the snapshot tests of every screen package pin (through `@testable import PixelKit`). They lived with the
// pixel dialogue box until S-18.6 retired it; the tests still set these two, so they stay here.
extension EnvironmentValues {
    /// Tests pin Reduce Motion with this; the system setting is read-only.
    @Entry var pixelReduceMotionOverride: Bool? = nil
    /// True while a view is drawn by `ImageRenderer` (the snapshot tests).
    @Entry var pixelRendersOffscreen = false
}
