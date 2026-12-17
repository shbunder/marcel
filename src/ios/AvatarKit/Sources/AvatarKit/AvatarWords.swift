/// An avatar in words.
extension AvatarLook {
    /// What every member has until they pick their own: the first Marcel.
    public static let pinkGiraffe = AvatarLook(code: "giraffe-00k8-0jeq")!

    /// "pink giraffe"
    public var shortName: String { "\(AvatarPalette(tint: tint).words.main) \(species.rawValue)" }

    /// "A pink giraffe with teal spots"
    public var inWords: String {
        let name = shortName, second = AvatarPalette(tint: tint).words.second
        let wears = switch species {
        case .giraffe, .narwhal, .octopus: "\(second) spots"
        case .crocodile: "\(second) toes"
        case .frog: "\(second) feet"
        case .rabbit: "\(Self.article(second)) \(second) scarf"
        case .axolotl: "\(second) gills"
        case .bat: "\(second) wing tips"
        case .duck: "\(Self.article(second)) \(second) bill"
        }
        return "\(Self.article(name).capitalized) \(name) with \(wears)"
    }

    private static func article(_ word: String) -> String { "aeiou".contains(word.prefix(1)) ? "an" : "a" }
}
