import Foundation

/// An avatar in words, in the language the app shows (MAR-250). A recipe's own `words` are English, the language the
/// recipes are written in; the fifteen ready-made animals each have their sentence in the catalog, and a recipe the app
/// does not know (a test's) keeps its own words.
extension AvatarLook {
    /// What a person reads or hears of this avatar: its recipe's words ("a golden giraffe with a bow"), with a capital.
    /// The stand-in has none yet.
    public var inWords: String {
        guard let recipe else { return String(localized: "No avatar picked yet", bundle: .module) }
        if let sentence = Self.sentence(recipe.name) { return sentence }
        guard let first = recipe.words.first else { return String(localized: "No avatar picked yet", bundle: .module) }
        return first.uppercased() + recipe.words.dropFirst()
    }

    /// The animal's name, for a person (`giraffe`, `giraf`); empty for the stand-in.
    public var shortName: String {
        isStandIn ? "" : Self.animal(code) ?? code
    }

    /// The sentence for one of the fifteen: the recipe's words with a capital, in the member's language.
    static func sentence(_ name: String) -> String? {
        switch name {
        case "giraffe": String(localized: "A golden giraffe with chestnut patches and a bow", bundle: .module)
        case "elephant": String(localized: "A grey elephant in a woolly hat", bundle: .module)
        case "rhino": String(localized: "A grey rhino with a bandana", bundle: .module)
        case "lion": String(localized: "A golden lion with a bandana", bundle: .module)
        case "tiger": String(localized: "An orange tiger with a bow", bundle: .module)
        case "duck": String(localized: "A yellow duck with an orange bill and a bow", bundle: .module)
        case "frog": String(localized: "A green frog with a scarf", bundle: .module)
        case "axolotl": String(localized: "A pale pink axolotl with deep pink gills and a flower", bundle: .module)
        case "crocodile": String(localized: "A green crocodile with a bandana", bundle: .module)
        case "narwhal": String(localized: "A grey-blue narwhal with a cream tusk and a bow on its head", bundle: .module)
        case "hedgehog": String(localized: "A brown hedgehog with a scarf", bundle: .module)
        case "raccoon": String(localized: "A grey raccoon with a bandit mask and a bandana", bundle: .module)
        case "owl": String(localized: "A brown owl with a cream face in a woolly hat", bundle: .module)
        case "bat": String(localized: "A dusky violet bat with a scarf", bundle: .module)
        case "unicorn": String(localized: "A white unicorn with a lilac and pink mane, a golden horn and a flower", bundle: .module)
        default: nil
        }
    }

    /// The animal's name for one of the fifteen, in the member's language.
    static func animal(_ name: String) -> String? {
        switch name {
        case "giraffe": String(localized: "giraffe", bundle: .module)
        case "elephant": String(localized: "elephant", bundle: .module)
        case "rhino": String(localized: "rhino", bundle: .module)
        case "lion": String(localized: "lion", bundle: .module)
        case "tiger": String(localized: "tiger", bundle: .module)
        case "duck": String(localized: "duck", bundle: .module)
        case "frog": String(localized: "frog", bundle: .module)
        case "axolotl": String(localized: "axolotl", bundle: .module)
        case "crocodile": String(localized: "crocodile", bundle: .module)
        case "narwhal": String(localized: "narwhal", bundle: .module)
        case "hedgehog": String(localized: "hedgehog", bundle: .module)
        case "raccoon": String(localized: "raccoon", bundle: .module)
        case "owl": String(localized: "owl", bundle: .module)
        case "bat": String(localized: "bat", bundle: .module)
        case "unicorn": String(localized: "unicorn", bundle: .module)
        default: nil
        }
    }
}
