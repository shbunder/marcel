import Foundation

/// Which avatar a member has: one of the fifteen ready-made animals, named by its short code (`giraffe`). The code never
/// changes. A member without one, a code the app does not know, or a recipe that breaks a rule, gets the stand-in: the
/// two square eyes on gold (the app icon).
public struct AvatarLook: Hashable, Sendable {
    /// The short code, `giraffe`; empty for the stand-in.
    public let code: String
    /// The recipe drawn; nil for the stand-in.
    let recipe: AvatarRecipe?

    /// The fifteen, in the owner's order: three rows of five (FIRST-2a shows them as a grid).
    public static let readyMade: [[AvatarLook]] = [
        ["giraffe", "elephant", "rhino", "lion", "tiger"],
        ["duck", "frog", "axolotl", "crocodile", "narwhal"],
        ["hedgehog", "raccoon", "owl", "bat", "unicorn"],
    ].map { row in row.map { AvatarLook(bundled: $0) } }

    /// What a member without an avatar sees.
    public static let standIn = AvatarLook(code: "", recipe: nil)

    private init(code: String, recipe: AvatarRecipe?) {
        self.code = code
        self.recipe = recipe
    }

    /// The bundled recipe for one of the fifteen. Never nil for those: the bundle is checked by the tests.
    private init(bundled code: String) {
        let data = Bundle.module.url(forResource: code, withExtension: "json", subdirectory: "recipes")
            .flatMap { try? Data(contentsOf: $0) }
        self.init(code: code, recipe: data.flatMap { try? AvatarRecipe.read($0) })
    }

    /// Reads a code. Nil when it is not one of the fifteen (an old code, or one this version does not know).
    public init?(code: String) {
        let name = code.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard Self.readyMade.joined().contains(where: { $0.code == name }) else { return nil }
        self.init(bundled: name)
    }

    /// The look for a stored code: the stand-in when there is none, or it is not one the app knows.
    public static func forCode(_ code: String?) -> AvatarLook {
        code.flatMap { AvatarLook(code: $0) } ?? .standIn
    }

    /// The look for a recipe's text (the format of `Resources/recipes`). The stand-in when it breaks a rule.
    public static func read(recipeJSON: String) -> AvatarLook {
        guard let recipe = try? AvatarRecipe.read(Data(recipeJSON.utf8)) else { return .standIn }
        return AvatarLook(code: recipe.name, recipe: recipe)
    }

    /// Whether this is the stand-in rather than one of the animals.
    public var isStandIn: Bool { recipe == nil }

    /// The chat bubble's colour; the stand-in's is the icon's gold.
    public var main: AvatarColour { palette.main }
    /// The buttons' colour, the opposite of the bubble's; the stand-in's is the icon's blue.
    public var second: AvatarColour { palette.second }

    /// The colours of this look; the stand-in's are the icon's.
    var palette: AvatarPalette { recipe?.light ?? .standIn }

    /// The animal's name, for a person (`giraffe`); empty for the stand-in.
    public var shortName: String { code }

    /// The stand-in is not one of the animals, so it is the only look without a name.
    public static func == (lhs: AvatarLook, rhs: AvatarLook) -> Bool { lhs.code == rhs.code && lhs.isStandIn == rhs.isStandIn }

    public func hash(into hasher: inout Hasher) {
        hasher.combine(code)
        hasher.combine(isStandIn)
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
