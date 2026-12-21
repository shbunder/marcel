import SwiftUI

/// The colour roles of the pixel-classic look, in a light and a dark variant. Components read
/// `PixelTheme(colorScheme)`; nothing in PixelKit uses a colour that is not on this list, which is what lets
/// `ContrastTests` check every pair of text and background in `textPairs`.
public struct PixelTheme: Sendable, Equatable {
    /// The screen behind everything.
    public var background: PixelColor
    /// The header strip; the ground of a code block.
    public var bar: PixelColor
    /// Inside cards and tables.
    public var card: PixelColor
    /// Main text.
    public var text: PixelColor
    /// Secondary text: quotes, table headers.
    public var muted: PixelColor
    /// Hard borders, rules and table lines.
    public var line: PixelColor
    /// A link's words and its "Open … →" button.
    public var link: PixelColor
    /// Inline code.
    public var code: PixelColor
    /// Italic words.
    public var emphasis: PixelColor

    public static let light = PixelTheme(
        background: .cream,
        bar: PixelColor(0xEFE4D6),
        card: PixelColor(0xFFFAF2),
        text: .ink,
        muted: PixelColor(0x6F5F63),
        line: .ink,
        link: PixelColor(0x4F6396),
        code: .teal,
        emphasis: .deep
    )

    public static let dark = PixelTheme(
        background: PixelColor(0x1D1719),
        bar: PixelColor(0x2A2124),
        card: PixelColor(0x251D20),
        text: PixelColor(0xF2E8E1),
        muted: PixelColor(0xB8A7A2),
        line: PixelColor(0xE9DCCD),
        link: PixelColor(0xA9B8E6),
        code: PixelColor(0x8CC2BF),
        emphasis: PixelColor(0xE89AAE)
    )

    public init(_ scheme: ColorScheme) {
        self = scheme == .dark ? .dark : .light
    }

    public init(
        background: PixelColor, bar: PixelColor, card: PixelColor, text: PixelColor, muted: PixelColor,
        line: PixelColor, link: PixelColor, code: PixelColor, emphasis: PixelColor
    ) {
        self.background = background
        self.bar = bar
        self.card = card
        self.text = text
        self.muted = muted
        self.line = line
        self.link = link
        self.code = code
        self.emphasis = emphasis
    }

    /// Every place a component puts text on a colour of this theme, by name. `ContrastTests` holds each one to
    /// WCAG AA for normal-size text (4.5:1): the pixel fonts are small, so no pair gets the large-text allowance.
    public var textPairs: [(name: String, text: PixelColor, on: PixelColor)] {
        var pairs: [(String, PixelColor, PixelColor)] = []
        for (surface, ground) in [("background", background), ("bar", bar), ("card", card)] {
            pairs += [
                ("text on \(surface)", text, ground), ("muted on \(surface)", muted, ground),
                ("link on \(surface)", link, ground), ("code on \(surface)", code, ground),
                ("emphasis on \(surface)", emphasis, ground),
            ]
        }
        return pairs
    }
}
