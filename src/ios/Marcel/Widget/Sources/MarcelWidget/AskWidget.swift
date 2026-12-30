import AvatarKit
import Foundation
import MarcelCore
import PixelKit
import SwiftUI

/// The home-screen widget (APP-WIDGET): the member's avatar on a tint of its main colour, and "Ask Juno" under it.
/// Tapping it opens the app at the conversation (`url`). It draws what the card says, so a rename or a new avatar in
/// the app shows on the home screen as soon as the app has written the card.
public enum AskWidget {
    /// What the widget opens: its own app, at the conversation. The app registers the scheme: `marcel`, or Marcel
    /// Test's `marcel-test` (MAR-356), so the widget of one never opens the other.
    public static let url = AppEdition.current.link("conversation")

    /// The words under the avatar. A phone not paired, or never told a name, asks Marcel.
    public static func title(_ card: WidgetCard?) -> String {
        String(localized: "Ask \(card?.name ?? Assistant.marcel.name)", bundle: .module)
    }

    /// The avatar to draw: the stand-in until one is picked, and for a code this version does not know.
    public static func look(_ card: WidgetCard?) -> AvatarLook { AvatarLook.forCode(card?.avatar) }

    /// The widget's background: the member's bubble colour, the soft tint of the avatar's main colour (ADR-015).
    public static func background(_ card: WidgetCard?, _ scheme: ColorScheme) -> Color {
        look(card).memberLook.bubble(scheme).color
    }
}

/// What the widget draws inside its rounded box. The extension puts `AskWidget.background` behind it.
public struct AskWidgetContent: View {
    let card: WidgetCard?
    @Environment(\.colorScheme) private var scheme

    public init(card: WidgetCard?) {
        self.card = card
    }

    public var body: some View {
        VStack(spacing: 8) {
            AvatarStillView(look: AskWidget.look(card), box: 76)
            Text(AskWidget.title(card))
                .font(.headline.weight(.bold))
                .foregroundStyle(Neutral.text(scheme).color)
                .multilineTextAlignment(.center)
                .lineLimit(2)
                .minimumScaleFactor(0.7)
                // The box does not grow: past this size the name would no longer fit beside the avatar.
                .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(AskWidget.title(card))
        .accessibilityAddTraits(.isButton)
    }
}

/// The widget as the how-to screen and the snapshot tests show it: its box, at the home screen's small size.
public struct AskWidgetPreview: View {
    let card: WidgetCard?
    /// The small widget's side on a 6.1-inch iPhone, in points.
    public static let side: CGFloat = 170
    @Environment(\.colorScheme) private var scheme

    public init(card: WidgetCard?) {
        self.card = card
    }

    public var body: some View {
        AskWidgetContent(card: card)
            .padding(16)
            .frame(width: Self.side, height: Self.side)
            .background(AskWidget.background(card, scheme), in: RoundedRectangle(cornerRadius: 22, style: .continuous))
    }
}

extension AvatarLook {
    /// The colours of this avatar as the app uses them (the same as MarcelChat's `MemberLook(_:)`).
    var memberLook: MemberLook {
        MemberLook(main: PixelColor(main), second: PixelColor(second))
    }
}

extension PixelColor {
    init(_ colour: AvatarColour) {
        self.init(UInt32(colour.red) << 16 | UInt32(colour.green) << 8 | UInt32(colour.blue))
    }
}
