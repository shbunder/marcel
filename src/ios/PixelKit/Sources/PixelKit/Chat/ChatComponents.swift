import SwiftUI

// The chat's bubble (ADR-007, wireframe Q1 v10): your message with its notch. Body text is the system font (Dynamic Type).

/// Your bubble's shape: rounded, with the bottom-right corner squared off (16, 16, 4, 16) so it reads "I said that".
public struct ChatBubbleShape: Shape {
    public static let radius: CGFloat = 16
    public static let notch: CGFloat = 4

    public init() {}

    public func path(in rect: CGRect) -> Path {
        UnevenRoundedRectangle(topLeadingRadius: Self.radius, bottomLeadingRadius: Self.radius,
                               bottomTrailingRadius: Self.notch, topTrailingRadius: Self.radius, style: .continuous)
            .path(in: rect)
    }
}

/// Your message: dark text on your helper's colour, in the notched bubble. The caller places it on the right.
public struct ChatBubble: View {
    public var text: String
    /// The helper's colour (its look, as drawn in light mode); nil for Marcel's rose.
    public var color: PixelColor?
    /// The member's own colours (ADR-015). When set, they win over `color`.
    public var look: MemberLook?

    @Environment(\.colorScheme) private var scheme

    public init(_ text: String, color: PixelColor? = nil) {
        self.text = text
        self.color = color
    }

    /// The member's bubble in the soft tint of their Marcel's colour.
    public init(_ text: String, look: MemberLook) {
        self.text = text
        self.look = look
    }

    public var body: some View {
        let palette = ChatPalette(scheme)
        Text(text)
            .font(.body)
            .foregroundStyle((look?.bubbleText(scheme) ?? palette.youInk).color)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .background((look?.bubble(scheme) ?? palette.bubble(color)).color, in: ChatBubbleShape())
    }
}
