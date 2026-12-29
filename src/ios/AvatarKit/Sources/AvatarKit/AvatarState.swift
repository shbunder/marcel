/// What the avatar shows.
public enum AvatarState: Hashable, Sendable {
    case idle
    case thinking
    /// `n` is the number of working tasks. The avatar's laptop shows one light per task, at most 3.
    case working(Int)
    case needsYou
    case done
    /// While Marcel reads or searches (the `reading` loop).
    case reading
    /// For a few seconds after something went wrong (the `error` loop).
    case error
    /// While Marcel's words arrive (the `talking` loop).
    case talking
    /// An idle mood, played now and then while Marcel is free (`mood_wink`, `mood_sleepy`, …), by its loop's name.
    case mood(String)

    /// Builds the state from a kind's name (`idle | thinking | working | needs_you | done`) and the number of
    /// running tasks. A name this version does not know shows `idle`, so a newer backend never breaks the avatar.
    public init(kind: String, activeTasks: Int? = nil) {
        switch kind {
        case "thinking": self = .thinking
        case "working": self = .working(activeTasks ?? 1)
        case "needs_you": self = .needsYou
        case "done": self = .done
        default: self = .idle
        }
    }

    /// What VoiceOver reads for the avatar, for an assistant called "Marcel".
    public var accessibilityDescription: String { accessibilityDescription(name: "Marcel") } // not shown: a name

    /// What VoiceOver reads for the avatar, with the assistant's own name: "Marcel is thinking".
    public func accessibilityDescription(name: String) -> String {
        switch self {
        case .idle, .mood: String(localized: "\(name) is free", bundle: .module)
        case .thinking: String(localized: "\(name) is thinking", bundle: .module)
        case .working(let n): String(localized: "\(name) is working on \(max(n, 0)) tasks", bundle: .module)
        case .needsYou: String(localized: "\(name) needs you", bundle: .module)
        case .done: String(localized: "\(name) is done", bundle: .module)
        case .reading: String(localized: "\(name) is reading", bundle: .module)
        case .error: String(localized: "\(name) ran into a problem", bundle: .module)
        case .talking: String(localized: "\(name) is writing", bundle: .module)
        }
    }
}
