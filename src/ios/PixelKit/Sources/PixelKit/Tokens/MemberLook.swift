import SwiftUI

/// The colours that follow a member's own Marcel (ADR-015). Every avatar has a main colour and an opposite second
/// colour. Everything else on screen is neutral.
///
/// - The member's bubble is a soft tint of the main colour.
/// - What the member taps to act (send, "Try again", "Do it") is the second colour, with dark text: the one thing
///   that pops on a screen.
/// - Marcel's own small signs (a working dot, a cursor) are the main colour.
public struct MemberLook: Equatable, Sendable {
    public var main: PixelColor
    public var second: PixelColor

    public init(main: PixelColor, second: PixelColor) {
        self.main = main
        self.second = second
    }

    /// Until a member has an avatar, the stand-in's colours: the gold and blue of the app icon.
    public static let standIn = MemberLook(main: PixelColor(0xEBC141), second: PixelColor(0x8FAFFC))

    /// What the member taps to act. Always with dark text (`buttonText`).
    public var button: PixelColor { second }
    /// Marcel's own small signs.
    public var sign: PixelColor { main }

    /// The member's bubble: half way from the main colour to the background in light mode, 70% of the way in dark.
    public func bubble(_ scheme: ColorScheme) -> PixelColor {
        scheme == .dark
            ? main.mixed(with: Neutral.background(.dark), amount: 0.7)
            : main.mixed(with: Neutral.background(.light), amount: 0.5)
    }

    /// Text on the bubble: dark in light mode, light in dark mode.
    public func bubbleText(_ scheme: ColorScheme) -> PixelColor {
        scheme == .dark ? Neutral.text(.dark) : Neutral.text(.light)
    }

    /// Text on a filled button: always dark. White on the full colour fails contrast (ADR-015).
    public var buttonText: PixelColor { Neutral.shadowGrey }
}

/// The neutral colours of the brand set (Kairos, `design/palette`): a plain background and its text.
public enum Neutral {
    /// Background in light mode; text in dark mode.
    public static let snow = PixelColor(0xFAF5F8)
    /// Background in dark mode; text in light mode.
    public static let shadowGrey = PixelColor(0x262425)

    public static func background(_ scheme: ColorScheme) -> PixelColor { scheme == .dark ? shadowGrey : snow }
    public static func text(_ scheme: ColorScheme) -> PixelColor { scheme == .dark ? snow : shadowGrey }
    /// The text field: a shade of the background, so it shows where to type without a frame.
    public static func field(_ scheme: ColorScheme) -> PixelColor {
        background(scheme).mixed(with: text(scheme), amount: 0.06)
    }
    /// Small secondary text (the status word, the work line): grey, and still 4.5:1 on the background.
    public static func quiet(_ scheme: ColorScheme) -> PixelColor {
        scheme == .dark ? PixelColor(0xA8A1A4) : PixelColor(0x6E6669)
    }
}

extension EnvironmentValues {
    /// The member's look, the one place every screen takes its colours from. Until an avatar is chosen ("Create your
    /// Marcel"), the stand-in's colours stand in, also on screens shown before a member is known.
    @Entry public var memberLook: MemberLook = .standIn
}
