import Foundation
import SwiftUI

/// One colour, in sRGB.
public struct AvatarColour: Hashable, Sendable {
    public let red, green, blue: UInt8

    init(red: UInt8, green: UInt8, blue: UInt8) {
        self.red = red
        self.green = green
        self.blue = blue
    }

    init(hex: Int) {
        self.init(red: UInt8(hex >> 16 & 255), green: UInt8(hex >> 8 & 255), blue: UInt8(hex & 255))
    }

    public var color: Color {
        Color(.sRGB, red: Double(red) / 255, green: Double(green) / 255, blue: Double(blue) / 255)
    }

    /// `#ebc141`
    public var hex: String { String(format: "#%02x%02x%02x", red, green, blue) }

    /// The amounts of light behind the three numbers, 0 to 1.
    var linear: (Double, Double, Double) {
        func light(_ value: UInt8) -> Double {
            let v = Double(value) / 255
            return v <= 0.04045 ? v / 12.92 : pow((v + 0.055) / 1.055, 2.4)
        }
        return (light(red), light(green), light(blue))
    }

    /// This colour moved part of the way (0 to 1) to another.
    func mixed(with other: AvatarColour, _ part: Double) -> AvatarColour {
        func mix(_ a: UInt8, _ b: UInt8) -> UInt8 { UInt8((Double(a) + (Double(b) - Double(a)) * part).rounded()) }
        return AvatarColour(red: mix(red, other.red), green: mix(green, other.green), blue: mix(blue, other.blue))
    }
}

/// OKLCH, a way to write colours in which equal steps look equal: how light, how intense, and the hue in degrees.
extension AvatarColour {
    /// A colour the screen cannot show loses intensity until it can, keeping its lightness and hue.
    init(lightness: Double, intensity: Double, hue: Double) {
        var intensity = intensity
        var rgb = Self.linear(lightness, intensity, hue)
        for _ in 0..<40 where !rgb.allSatisfy({ $0 >= -0.0005 && $0 <= 1.0005 }) {
            intensity *= 0.94
            rgb = Self.linear(lightness, intensity, hue)
        }
        let bytes = rgb.map { value -> UInt8 in
            let v = min(1, max(0, value))
            return Self.byte(v <= 0.0031308 ? 12.92 * v : 1.055 * pow(v, 1 / 2.4) - 0.055)
        }
        self.init(red: bytes[0], green: bytes[1], blue: bytes[2])
    }

    /// A colour of the painter's wheel (HSL), three quarters intense and a little lighter than the middle.
    init(wheel degrees: Double) {
        let saturation = 0.75, lightness = 0.6
        let reach = saturation * min(lightness, 1 - lightness)
        func part(_ n: Double) -> UInt8 {
            let k = (n + turned(degrees) / 30).truncatingRemainder(dividingBy: 12)
            return Self.byte(lightness - reach * max(-1, min(k - 3, 9 - k, 1)))
        }
        self.init(red: part(0), green: part(8), blue: part(4))
    }

    var lightness: Double {
        let (l, m, s) = cones
        return 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s
    }

    var hue: Double {
        let (l, m, s) = cones
        let a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
        let b = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
        return turned(atan2(b, a) * 180 / .pi)
    }

    private var cones: (Double, Double, Double) {
        let (r, g, b) = linear
        return (cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b),
                cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b),
                cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b))
    }

    private static func linear(_ lightness: Double, _ intensity: Double, _ hue: Double) -> [Double] {
        let a = intensity * cos(hue * .pi / 180), b = intensity * sin(hue * .pi / 180)
        let l = pow(lightness + 0.3963377774 * a + 0.2158037573 * b, 3)
        let m = pow(lightness - 0.1055613458 * a - 0.0638541728 * b, 3)
        let s = pow(lightness - 0.0894841775 * a - 1.291485548 * b, 3)
        return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s]
    }

    private static func byte(_ value: Double) -> UInt8 { UInt8((min(1, max(0, value)) * 255).rounded()) }
}

/// The same angle, from 0 up to 360.
private func turned(_ degrees: Double) -> Double {
    let rest = degrees.truncatingRemainder(dividingBy: 360)
    return rest < 0 ? rest + 360 : rest
}

/// How far `hue` is from `centre`, from -180 to 180.
private func turn(from centre: Double, to hue: Double) -> Double { turned(hue - centre + 180) - 180 }

/// The contrast between two colours, from 1 (none) to 21 (black on white), as WCAG measures it.
func contrast(_ a: AvatarColour, _ b: AvatarColour) -> Double {
    func light(_ c: AvatarColour) -> Double { let (r, g, b) = c.linear; return 0.2126 * r + 0.7152 * g + 0.0722 * b }
    let (x, y) = (light(a), light(b))
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)
}

/// Every colour an avatar is drawn with. Its two colours come from the recipe's wheel angle and shift: the bubble is
/// the main colour, the buttons and the accessory the opposite, all at the same steps of lightness and intensity.
struct AvatarPalette: Sendable {
    enum Background: Sendable { case light, dark }

    /// The chat bubble.
    let main: AvatarColour
    /// The buttons.
    let second: AvatarColour
    /// The accessory: the button's hue, 0.12 darker and a quarter less intense (OKLCH); `A` is its shade.
    let accessory: AvatarColour
    private let accessoryShade: AvatarColour
    private var inks: [Ink: AvatarColour]

    init(wheel: Double, shift: Int) {
        let body = Self.clean(wheel)
        let bodyWheel = body > 50 && body <= 62 ? 42 : body
        let hue = AvatarColour(wheel: bodyWheel).hue
        let secondHue = AvatarColour(wheel: Self.clean(wheel + 180 + Double(shift))).hue
        main = AvatarColour(lightness: 0.72 + 0.17 * Self.lift(hue), intensity: 0.135 + 0.02 * Self.lift(hue), hue: hue)
        let secondLightness = 0.76 + 0.12 * Self.lift(secondHue), secondIntensity = 0.125 + 0.02 * Self.lift(secondHue)
        second = AvatarColour(lightness: secondLightness, intensity: secondIntensity, hue: secondHue)
        accessory = AvatarColour(lightness: secondLightness - 0.12, intensity: secondIntensity * 0.75, hue: secondHue)
        accessoryShade = AvatarColour(lightness: secondLightness - 0.22, intensity: secondIntensity * 0.75 + 0.01,
                                      hue: secondHue)
        inks = Self.fixed.merging([ink("a"): accessory, ink("A"): accessoryShade]) { $1 }
        inks[ink("o")] = AvatarColour(hex: 0x2a1d24)
    }

    /// The stand-in's palette: the two colours of the app icon, gold and blue; its eyes are the dark brown of the icon.
    private init(main: AvatarColour, second: AvatarColour) {
        self.main = main
        self.second = second
        accessory = second
        accessoryShade = second
        inks = Self.fixed
        inks[ink("o")] = AvatarColour(hex: 0x3a2208)
        inks[ink("G")] = main
    }

    static let standIn = AvatarPalette(main: AvatarColour(hex: 0xebc141), second: AvatarColour(hex: 0x8faffc))

    func colour(of ink: Ink) -> AvatarColour { inks[ink]! }

    /// The palette of one recipe: its own natural colours, painted on one background. `main` is the animal's colour
    /// (not the app's); the outline is #2a1d24, and on a dark background 70% of the way to the animal's colour.
    func recipe(main animal: AvatarColour, extra: [Character: AvatarColour], background: Background) -> AvatarPalette {
        let black = AvatarColour(hex: 0x000000), white = AvatarColour(hex: 0xffffff)
        let outline = AvatarColour(hex: 0x2a1d24)
        var palette = self
        func set(_ letter: Character, _ colour: AvatarColour) {
            if let found = recipeInk(letter) { palette.inks[found] = colour }
        }
        set("b", animal)
        set("B", animal.mixed(with: black, 0.18))
        set("c", animal.mixed(with: white, 0.55))
        set("d", AvatarColour(hex: 0x3a2a2e))
        set("i", animal.mixed(with: AvatarColour(hex: 0xff8fa3), 0.55))
        set("g", AvatarColour(hex: 0x9a9397))
        set("y", AvatarColour(hex: 0xf6c344))
        set("r", AvatarColour(hex: 0xe8435a))
        set("k", outline)
        for (letter, colour) in extra {
            set(letter, colour)
            set(Character(letter.uppercased()), colour.mixed(with: black, 0.18))
        }
        palette.inks[ink("o")] = background == .light ? outline : animal.mixed(with: outline, 0.7)
        return palette
    }

    /// The inks that are the same for every avatar. `S`, the shadow on the ground, is see-through: `shadowOpacity`.
    private static let fixed: [Ink: AvatarColour] = [
        ink("w"): AvatarColour(hex: 0xFFFFFF),
        ink("c"): AvatarColour(hex: 0xFAF5F8), ink("p"): AvatarColour(hex: 0xF7A6B8),  // the laptop's heart, blush
        ink("r"): AvatarColour(hex: 0xA8324E), ink("R"): AvatarColour(hex: 0xFF8FA6),  // mouth, tongue
        ink("t"): AvatarColour(hex: 0xA5E4FF), ink("T"): AvatarColour(hex: 0x4AA8E8),  // sweat
        ink("y"): AvatarColour(hex: 0xFFD83D),                                         // stars, marks
        ink("h"): AvatarColour(hex: 0xFF4D6D),                                         // hearts
        ink("S"): AvatarColour(hex: 0x3C1E3C),
    ]
    static let shadowOpacity = 41.0 / 255

    /// Yellow only looks yellow when it is light, so hues near it are lifted; aqua gets a smaller lift.
    private static func lift(_ hue: Double) -> Double {
        func near(_ centre: Double, _ width: Double) -> Double { max(0, 1 - abs(turn(from: centre, to: hue)) / width) }
        return near(106, 42) + 0.5 * near(197, 34)
    }

    /// The band between yellow and green (olive, pear, acid lime) is skipped.
    private static func clean(_ wheel: Double) -> Double {
        let angle = turned(wheel)
        return angle > 62 && angle < 106 ? (angle < 84 ? 58 : 110) : angle
    }
}
