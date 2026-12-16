import Foundation

/// The nine animals an avatar can be.
public enum AvatarSpecies: String, CaseIterable, Sendable {
    case giraffe, crocodile, frog, rabbit, narwhal, axolotl, octopus, bat, duck
}

/// Which avatar a member has: an animal, a form (its temperament) and a tint (its two colours). Written as a short
/// code, `giraffe-00k8-0jeq`; the same code is the same avatar on every phone.
public struct AvatarLook: Hashable, Sendable {
    public let species: AvatarSpecies
    let form: Int
    let tint: Int

    /// Form and tint are four characters each, 0–9 and a–z.
    static let span = 36 * 36 * 36 * 36

    init(species: AvatarSpecies, form: Int, tint: Int) {
        self.species = species
        self.form = form
        self.tint = tint
    }

    /// Reads a code. Nil when it is not one, or names an animal this version does not know.
    public init?(code: String) {
        let parts = code.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            .split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 3, let species = AvatarSpecies(rawValue: String(parts[0])),
              let form = Self.number(parts[1]), let tint = Self.number(parts[2])
        else { return nil }
        self.init(species: species, form: form, tint: tint)
    }

    public var code: String { "\(species.rawValue)-\(Self.text(form))-\(Self.text(tint))" }

    /// The colour of its body: the member's message bubble is a soft tint of it (ADR-015).
    public var main: AvatarColour { AvatarPalette(tint: tint).main }
    /// The opposite colour, on its markings: what the member taps has this colour (ADR-015).
    public var second: AvatarColour { AvatarPalette(tint: tint).second }

    /// What a shuffle leaves as it is.
    public enum Kept: Sendable { case animal, colours }

    /// Any avatar.
    public static func shuffled(using generator: inout some RandomNumberGenerator) -> AvatarLook {
        AvatarLook(species: AvatarSpecies.allCases.randomElement(using: &generator)!,
                   form: .random(in: 0..<span, using: &generator), tint: .random(in: 0..<span, using: &generator))
    }

    public static func shuffled() -> AvatarLook {
        var generator = SystemRandomNumberGenerator()
        return shuffled(using: &generator)
    }

    /// Another avatar that keeps this one's animal, in two other colours, or its colours, on another animal.
    public func shuffled(keeping kept: Kept, using generator: inout some RandomNumberGenerator) -> AvatarLook {
        var new: AvatarLook
        repeat {
            new = Self.shuffled(using: &generator)
        } while kept == .animal ? (new.main, new.second) == (main, second) : new.species == species
        return switch kept {
        case .animal: AvatarLook(species: species, form: new.form, tint: new.tint)
        case .colours: AvatarLook(species: new.species, form: new.form, tint: tint)
        }
    }

    public func shuffled(keeping kept: Kept) -> AvatarLook {
        var generator = SystemRandomNumberGenerator()
        return shuffled(keeping: kept, using: &generator)
    }

    private static func number(_ text: Substring) -> Int? {
        let known = text.utf8.allSatisfy { (48...57).contains($0) || (97...122).contains($0) }
        return text.count == 4 && known ? Int(text, radix: 36) : nil
    }

    private static func text(_ number: Int) -> String {
        let digits = String(number, radix: 36)
        return String(repeating: "0", count: 4 - digits.count) + digits
    }
}

/// Random-looking numbers that are the same on every phone for the same seed (the mulberry32 method).
struct SeededNumbers {
    private var state: UInt32

    init(seed: UInt32) { state = seed }

    /// The next number, from 0 up to but not including 1.
    mutating func next() -> Double {
        state &+= 0x6D2B_79F5
        var mixed = (state ^ (state >> 15)) &* (1 | state)
        mixed = (mixed &+ (mixed ^ (mixed >> 7)) &* (61 | mixed)) ^ mixed
        return Double(mixed ^ (mixed >> 14)) / 4_294_967_296
    }
}

/// Picks one of `choices` by its weight; `roll` is a random number from 0 up to 1.
func weighted<Choice>(_ choices: [(Choice, weight: Int)], roll: Double) -> Choice {
    var left = roll * Double(choices.reduce(0) { $0 + $1.weight })
    for (choice, weight) in choices {
        left -= Double(weight)
        if left < 0 { return choice }
    }
    return choices[0].0
}
