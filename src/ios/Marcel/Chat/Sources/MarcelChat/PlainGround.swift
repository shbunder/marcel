import PixelKit
import SwiftUI

/// The ground behind the avatar at the top of the conversation (ADR-025, APP-4c): the screen's own background colour,
/// no blur and no glow. Older messages scroll up behind it and fade out just under the avatar, over `fade` points, then
/// are gone behind the avatar and its word. It reaches up behind the status bar too.
struct PlainGround: View {
    /// The height of the status bar above the safe area, which the ground also covers.
    var statusBar: CGFloat
    @Environment(\.colorScheme) private var scheme

    /// As tall as the room above the first message, so the oldest message, scrolled to the top, is not faded.
    nonisolated static let fade: CGFloat = FeedMetrics.inset

    var body: some View {
        let ground = Neutral.background(scheme).color
        VStack(spacing: 0) {
            ground
            LinearGradient(colors: [ground, ground.opacity(0)], startPoint: .top, endPoint: .bottom)
                .frame(height: Self.fade)
        }
        .padding(.top, -statusBar)
        .padding(.bottom, -Self.fade)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

extension View {
    /// Stands this view, the top of the conversation, on the plain ground.
    func onPlainGround(statusBar: CGFloat = 0) -> some View {
        background { PlainGround(statusBar: statusBar) }
    }
}
