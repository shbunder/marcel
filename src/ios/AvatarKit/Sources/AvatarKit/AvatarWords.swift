extension AvatarLook {
    /// What a person reads or hears of this avatar: its recipe's words ("a golden giraffe with a bow"), with a capital.
    /// The stand-in has none yet.
    public var inWords: String {
        guard let words = recipe?.words, let first = words.first else { return "No avatar picked yet" }
        return first.uppercased() + words.dropFirst()
    }
}
