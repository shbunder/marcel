import Foundation

/// An avatar in words, in the language the app shows (MAR-250).
///
/// Dutch puts an -e on a colour before most nouns ("een blauwe giraf", "blauwe vlekken"), but not after "een" before a
/// het-word ("een blauw konijn"). Each colour therefore has two entries in the catalog: the plain one, and the one
/// "before a noun"; in English both are the same word.
extension AvatarLook {
    /// What every member has until they pick their own: the first Marcel.
    public static let pinkGiraffe = AvatarLook(code: "giraffe-00k8-0jeq")!

    /// "pink giraffe"
    public var shortName: String {
        "\(Self.colour(AvatarPalette(tint: tint).words.main, beforeANoun: species != .rabbit)) \(Self.animal(species))"
    }

    /// "the pink giraffe": in Dutch the article depends on the animal ("de roze giraf", "het blauwe konijn").
    public var shortNameWithThe: String {
        let colour = Self.colour(AvatarPalette(tint: tint).words.main, beforeANoun: true)
        return switch species {
        case .giraffe: String(localized: "the \(colour) giraffe", bundle: .module)
        case .crocodile: String(localized: "the \(colour) crocodile", bundle: .module)
        case .frog: String(localized: "the \(colour) frog", bundle: .module)
        case .rabbit: String(localized: "the \(colour) rabbit", bundle: .module)
        case .narwhal: String(localized: "the \(colour) narwhal", bundle: .module)
        case .axolotl: String(localized: "the \(colour) axolotl", bundle: .module)
        case .octopus: String(localized: "the \(colour) octopus", bundle: .module)
        case .bat: String(localized: "the \(colour) bat", bundle: .module)
        case .duck: String(localized: "the \(colour) duck", bundle: .module)
        }
    }

    /// "A pink giraffe with teal spots"
    public var inWords: String {
        let words = AvatarPalette(tint: tint).words
        let name = shortName, second = Self.colour(words.second, beforeANoun: true)
        // "a" or "an" goes by the English word; in Dutch both are "een".
        let an = Self.startsWithAVowel(words.second)
        let wears = switch species {
        case .giraffe, .narwhal, .octopus: String(localized: "\(second) spots", bundle: .module)
        case .crocodile: String(localized: "\(second) toes", bundle: .module)
        case .frog: String(localized: "\(second) feet", bundle: .module)
        case .rabbit:
            an ? String(localized: "an \(second) scarf", bundle: .module)
                : String(localized: "a \(second) scarf", bundle: .module)
        case .axolotl: String(localized: "\(second) gills", bundle: .module)
        case .bat: String(localized: "\(second) wing tips", bundle: .module)
        case .duck:
            an ? String(localized: "an \(second) bill", bundle: .module)
                : String(localized: "a \(second) bill", bundle: .module)
        }
        return Self.startsWithAVowel(words.main)
            ? String(localized: "An \(name) with \(wears)", bundle: .module)
            : String(localized: "A \(name) with \(wears)", bundle: .module)
    }

    private static func startsWithAVowel(_ word: String) -> Bool { "aeiou".contains(word.prefix(1)) }

    /// The animal's name.
    static func animal(_ species: AvatarSpecies) -> String {
        switch species {
        case .giraffe: String(localized: "giraffe", bundle: .module)
        case .crocodile: String(localized: "crocodile", bundle: .module)
        case .frog: String(localized: "frog", bundle: .module)
        case .rabbit: String(localized: "rabbit", bundle: .module)
        case .narwhal: String(localized: "narwhal", bundle: .module)
        case .axolotl: String(localized: "axolotl", bundle: .module)
        case .octopus: String(localized: "octopus", bundle: .module)
        case .bat: String(localized: "bat", bundle: .module)
        case .duck: String(localized: "duck", bundle: .module)
        }
    }

    /// A colour's word (`AvatarPalette.words`) as the member reads it, plain or before a noun.
    static func colour(_ word: String, beforeANoun: Bool) -> String {
        switch (word, beforeANoun) {
        case ("coral", false): String(localized: "coral", bundle: .module)
        case ("coral", true): String(localized: "coral (before a noun)", bundle: .module)
        case ("orange", false): String(localized: "orange", bundle: .module)
        case ("orange", true): String(localized: "orange (before a noun)", bundle: .module)
        case ("gold", false): String(localized: "gold", bundle: .module)
        case ("gold", true): String(localized: "gold (before a noun)", bundle: .module)
        case ("yellow", false): String(localized: "yellow", bundle: .module)
        case ("yellow", true): String(localized: "yellow (before a noun)", bundle: .module)
        case ("green", false): String(localized: "green", bundle: .module)
        case ("green", true): String(localized: "green (before a noun)", bundle: .module)
        case ("teal", false): String(localized: "teal", bundle: .module)
        case ("teal", true): String(localized: "teal (before a noun)", bundle: .module)
        case ("turquoise", false): String(localized: "turquoise", bundle: .module)
        case ("turquoise", true): String(localized: "turquoise (before a noun)", bundle: .module)
        case ("sky blue", false): String(localized: "sky blue", bundle: .module) // not shown: the name in code
        case ("sky blue", true): String(localized: "sky blue (before a noun)", bundle: .module) // not shown: the same
        case ("blue", false): String(localized: "blue", bundle: .module)
        case ("blue", true): String(localized: "blue (before a noun)", bundle: .module)
        case ("violet", false): String(localized: "violet", bundle: .module)
        case ("violet", true): String(localized: "violet (before a noun)", bundle: .module)
        case ("purple", false): String(localized: "purple", bundle: .module)
        case ("purple", true): String(localized: "purple (before a noun)", bundle: .module)
        case ("pink", false): String(localized: "pink", bundle: .module)
        case ("pink", true): String(localized: "pink (before a noun)", bundle: .module)
        default: word
        }
    }
}
