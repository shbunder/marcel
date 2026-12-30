import AvatarKit
import Foundation
import MarcelCore
import PixelKit
import SwiftUI

/// Marcel in the Dynamic Island and on the lock screen (MAR-372), as the owner approved the drawing on 30 December 2026.
/// The animal says one thing at a time (design/around-the-avatar): its name when nothing goes on, "Working" while a turn
/// runs, the orange "?" or "!" when it waits for the member. What it never says is what a question is about: anyone
/// near the phone can read the lock screen. The widget extension puts these views in Apple's places
/// (`ActivityConfiguration`); here they are drawn and tested.
public enum IslandWords {
    /// Small, on the right of the animal: the name, "Working", or the sign.
    public static func small(_ state: MarcelIsland.ContentState) -> String {
        if let sign = state.doing.sign { return sign }
        return state.doing == .working ? String(localized: "Working", bundle: .module) : state.name
    }

    /// Held down and on the lock screen: the first line. Never what a question is about.
    public static func line(_ state: MarcelIsland.ContentState) -> String {
        switch state.doing {
        case .free: String(localized: "\(state.name) is here for you", bundle: .module)
        case .working: String(localized: "\(state.name) is working on it", bundle: .module)
        case .asks: String(localized: "\(state.name) asks you something", bundle: .module)
        case .needs: String(localized: "\(state.name) needs you", bundle: .module)
        }
    }

    /// Held down: the second line, under the first.
    public static func secondLine(_ state: MarcelIsland.ContentState) -> String {
        switch state.doing {
        case .free: String(localized: "From any app, one tap away.", bundle: .module)
        case .working: String(localized: "You can close Marcel; this keeps up.", bundle: .module)
        case .asks, .needs: String(localized: "Open it to see what and answer.", bundle: .module)
        }
    }

    /// Held down: the one button. No Yes and No: the member sees the whole mail or event first.
    public static func button(_ state: MarcelIsland.ContentState) -> String {
        switch state.doing {
        case .free: String(localized: "Ask \(state.name)", bundle: .module)
        case .working: String(localized: "Open", bundle: .module)
        case .asks, .needs: String(localized: "Look at it", bundle: .module)
        }
    }

    /// What VoiceOver reads for the island: the first line.
    public static func spoken(_ state: MarcelIsland.ContentState) -> String { line(state) }
}

/// The colours of the island: the orange of the sign (design/around-the-avatar, the same as "needs you" in the app).
enum IslandColors {
    static let sign = PixelColor(0xF6AA1C)
}

/// The animal's head, cut from the still avatar: about 21 points high, so it is recognised at the island's size.
public struct IslandHead: View {
    let avatar: String?
    let height: CGFloat

    public init(avatar: String?, height: CGFloat = 21) {
        self.avatar = avatar
        self.height = height
    }

    /// The still avatar's box for a head of this height: the head is about 3/10 of the box, just above its middle.
    private var box: CGFloat { height / 0.3 }

    public var body: some View {
        AvatarStillView(look: AvatarLook.forCode(avatar), box: box)
            .offset(y: box * 0.05)
            .frame(width: height * 1.6, height: height)
            .clipped()
            .accessibilityHidden(true)
    }
}

/// The orange sign, "?" or "!", in the pixel font on its own plate.
public struct IslandSign: View {
    let sign: String

    public init(sign: String) {
        self.sign = sign
    }

    public var body: some View {
        Text(verbatim: sign)
            .font(.custom(PixelFonts.labelFace, size: 13, relativeTo: .caption))
            .foregroundStyle(Neutral.shadowGrey.color)
            .frame(minWidth: 18, minHeight: 18)
            .background(IslandColors.sign.color)
            .accessibilityHidden(true)
    }
}

/// Small, in the island: the head on the left.
public struct IslandLeading: View {
    let state: MarcelIsland.ContentState

    public init(state: MarcelIsland.ContentState) {
        self.state = state
    }

    public var body: some View {
        IslandHead(avatar: state.avatar)
    }
}

/// Small, in the island: the name, "Working", or the sign on the right.
public struct IslandTrailing: View {
    let state: MarcelIsland.ContentState

    public init(state: MarcelIsland.ContentState) {
        self.state = state
    }

    public var body: some View {
        if let sign = state.doing.sign {
            IslandSign(sign: sign)
        } else {
            Text(IslandWords.small(state))
                .font(.caption.weight(.semibold))
                .foregroundStyle(.white)
                .lineLimit(1)
                .frame(maxWidth: 72)
        }
    }
}

/// Held down: the whole animal, one plain line with a second under it, and one button.
public struct IslandExpanded: View {
    let state: MarcelIsland.ContentState
    let link: URL

    public init(state: MarcelIsland.ContentState, link: URL? = nil) {
        self.state = state
        self.link = link ?? MarcelIsland.link(state.doing)
    }

    public var body: some View {
        HStack(alignment: .center, spacing: 12) {
            ZStack(alignment: .topLeading) {
                AvatarStillView(look: AvatarLook.forCode(state.avatar), box: 56)
                if let sign = state.doing.sign { IslandSign(sign: sign) }
            }
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(IslandWords.line(state))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(.white)
                    .lineLimit(1)
                    .minimumScaleFactor(0.8)
                Text(IslandWords.secondLine(state))
                    .font(.caption)
                    .foregroundStyle(.white.opacity(0.7))
                    .lineLimit(2)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Link(destination: link) {
                Text(IslandWords.button(state))
                    .font(.caption.weight(.bold))
                    .foregroundStyle(Neutral.shadowGrey.color)
                    .lineLimit(1)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(AvatarLook.forCode(state.avatar).memberLook.button.color, in: Capsule())
            }
        }
        .accessibilityElement(children: .contain)
    }
}

/// On the lock screen (and as the banner on a phone without the Dynamic Island): the same animal and one line.
public struct IslandLockScreen: View {
    let state: MarcelIsland.ContentState
    @Environment(\.colorScheme) private var scheme

    public init(state: MarcelIsland.ContentState) {
        self.state = state
    }

    public var body: some View {
        HStack(spacing: 12) {
            ZStack(alignment: .topLeading) {
                AvatarStillView(look: AvatarLook.forCode(state.avatar), box: 48)
                if let sign = state.doing.sign { IslandSign(sign: sign) }
            }
            Text(IslandWords.line(state))
                .font(.headline)
                .foregroundStyle(Neutral.text(scheme).color)
                .lineLimit(2)
                .minimumScaleFactor(0.8)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(16)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(IslandWords.spoken(state))
    }

    /// The lock screen's ground behind it: the member's bubble colour, as the home-screen widget has.
    public static func background(_ state: MarcelIsland.ContentState, _ scheme: ColorScheme) -> Color {
        AvatarLook.forCode(state.avatar).memberLook.bubble(scheme).color
    }
}

/// The three forms together as the owner's drawing shows them, for the snapshot tests: small in the black island, held
/// down, and on the lock screen. iOS draws the island's black and its shape itself; here they stand in.
public struct IslandPreview: View {
    let state: MarcelIsland.ContentState
    /// The width of a 6.1-inch iPhone's lock screen, less its margins, in points.
    public static let width: CGFloat = 360
    @Environment(\.colorScheme) private var scheme

    public init(state: MarcelIsland.ContentState) {
        self.state = state
    }

    public var body: some View {
        VStack(spacing: 16) {
            HStack {
                IslandLeading(state: state)
                Spacer(minLength: 40)
                IslandTrailing(state: state)
            }
            .padding(.horizontal, 14)
            .frame(width: 250, height: 37)
            .background(Color.black, in: Capsule())
            IslandExpanded(state: state)
                .padding(16)
                .background(Color.black, in: RoundedRectangle(cornerRadius: 44, style: .continuous))
            IslandLockScreen(state: state)
                .background(IslandLockScreen.background(state, scheme),
                            in: RoundedRectangle(cornerRadius: 22, style: .continuous))
        }
        .frame(width: Self.width)
    }
}
