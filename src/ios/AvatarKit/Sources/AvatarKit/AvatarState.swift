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

    /// The loop in the sprite sheet that plays this state.
    /// `working(n)` clamps n to 1…3: the sheet has `working1`, `working2` and `working3`. `reading` and `error` are
    /// extra loops; a sheet without them plays idle.
    public var loopName: String {
        switch self {
        case .idle: "idle"
        case .thinking: "thinking"
        case .working(let n): "working\(min(max(n, 1), 3))"
        case .needsYou: "needs_you"
        case .done: "done"
        case .reading: "reading"
        case .error: "error"
        case .talking: "talking"
        case .mood(let loop): loop
        }
    }

    /// What VoiceOver reads for the avatar, for an assistant called "Marcel".
    public var accessibilityDescription: String { accessibilityDescription(name: "Marcel") }

    /// What VoiceOver reads for the avatar, with the assistant's own name: "Marcel is thinking".
    public func accessibilityDescription(name: String) -> String {
        switch self {
        case .idle, .mood: "\(name) is free"
        case .thinking: "\(name) is thinking"
        case .working(let n): n == 1 ? "\(name) is working on 1 task" : "\(name) is working on \(max(n, 0)) tasks"
        case .needsYou: "\(name) needs you"
        case .done: "\(name) is done"
        case .reading: "\(name) is reading"
        case .error: "\(name) ran into a problem"
        case .talking: "\(name) is writing"
        }
    }
}
