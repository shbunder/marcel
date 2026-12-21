import SwiftUI

/// The chat's colours (ADR-007, wireframe Q1 v10, light and dark): your bubbles in your helper's colour with dark text,
/// the composer's strip and field, and the send button in Marcel's rose.
public struct ChatPalette: Equatable, Sendable {
    /// Text on the strip and the field.
    public var ink: PixelColor
    public var muted: PixelColor
    /// Your bubble when the helper has no colour of its own (Marcel's rose).
    public var you: PixelColor
    /// Text on your bubble.
    public var youInk: PixelColor
    /// The composer's strip.
    public var card: PixelColor
    /// The thin line above the composer.
    public var line: PixelColor
    /// The field's ground, and the disabled send button's.
    public var well: PixelColor
    /// The send button, and the field's cursor.
    public var accent: PixelColor
    /// The arrow on the send button.
    public var onAccent: PixelColor

    public static let light = ChatPalette(
        ink: PixelColor(0x2A1D24), muted: PixelColor(0x7A6A6F),
        you: PixelColor(0xF08AA0), youInk: PixelColor(0x3A1F35), card: PixelColor(0xFFFFFF),
        line: PixelColor(0xE6DDE2), well: PixelColor(0xF5F1F3),
        accent: PixelColor(0xB8405E), onAccent: PixelColor(0xFFFFFF))

    public static let dark = ChatPalette(
        ink: PixelColor(0xF2E8E1), muted: PixelColor(0xB8A7A2),
        you: PixelColor(0xE07A93), youInk: PixelColor(0x2A1020), card: PixelColor(0x2D2530),
        line: PixelColor(0x43384A), well: PixelColor(0x1F191F),
        accent: PixelColor(0xFF8AA5), onAccent: PixelColor(0x2D2530))

    public init(_ scheme: ColorScheme) {
        self = scheme == .dark ? .dark : .light
    }

    init(ink: PixelColor, muted: PixelColor, you: PixelColor, youInk: PixelColor, card: PixelColor, line: PixelColor,
         well: PixelColor, accent: PixelColor, onAccent: PixelColor) {
        self.ink = ink
        self.muted = muted
        self.you = you
        self.youInk = youInk
        self.card = card
        self.line = line
        self.well = well
        self.accent = accent
        self.onAccent = onAccent
    }

    var isDark: Bool { self == .dark }

    /// Your bubble in a helper's colour (its look's colour, as drawn in light mode). In dark mode it is a shade
    /// darker, like the wireframe's rose. Either way it is lightened until the dark text on it reaches 4.5:1, so a
    /// dark colour such as "ink" still gives a readable bubble.
    public func bubble(_ base: PixelColor?) -> PixelColor {
        // Marcel's rose is the wireframe's own bubble colour, in both themes.
        guard let base, base != ChatPalette.light.you else { return you }
        var fill = isDark ? base.mixed(with: PixelColor(0x000000), amount: 0.08) : base
        var step = 0
        while fill.contrast(with: youInk) < 4.5, step < 20 {
            fill = fill.mixed(with: PixelColor(0xFFFFFF), amount: 0.1)
            step += 1
        }
        return fill
    }

    /// The text pairs the chat draws, each held to 4.5:1 by PixelKit's `ChatScreensTests`.
    public var textPairs: [(name: String, text: PixelColor, on: PixelColor)] {
        let pairs: [(String, PixelColor, PixelColor)] = [
            ("ink on card", ink, card), ("muted on card", muted, card), ("ink on well", ink, well),
            ("muted on well", muted, well), ("your text on your bubble", youInk, you),
            ("text on the send button", onAccent, accent),
        ]
        return pairs
    }
}

extension PixelColor {
    /// This colour moved `amount` (0…1) of the way towards `other`.
    public func mixed(with other: PixelColor, amount: Double) -> PixelColor {
        func mix(_ a: UInt8, _ b: UInt8) -> UInt32 { UInt32((Double(a) + (Double(b) - Double(a)) * amount).rounded()) }
        return PixelColor((mix(red, other.red) << 16) | (mix(green, other.green) << 8) | mix(blue, other.blue))
    }
}
