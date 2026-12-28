import Foundation

/// A message of the member that Marcel did not answer, as far as this phone knows. The backend keeps nothing of a
/// failed turn, so the phone keeps it until it is sent again or dismissed (ADR-015), from before the first try, so it
/// is still there when the app closes meanwhile (MAR-98).
public struct UnsentMessage: Codable, Equatable, Identifiable, Sendable {
    /// The id it was last sent under. The backend keeps a message it answered under that id.
    public var id: String
    /// The ids of the tries before that one. Nil when there was none.
    public var earlier: [String]?
    public var text: String
    /// Why it was not answered, in plain words: the backend's sentence, or the app's when the connection failed.
    public var reason: String
    /// The backend's code (`took_too_long`, `daily_limit`, `failed`); nil when the connection failed.
    public var code: String?
    /// At the daily limit: when the family's new day begins, and sending it again can help (MAR-205).
    public var tryAgainAt: Date?
    /// Whose words these are. Nil for one kept before this was recorded.
    public var owner: UnsentOwner?

    public init(id: String = UUID().uuidString, text: String, reason: String, code: String? = nil,
                earlier: [String]? = nil, tryAgainAt: Date? = nil, owner: UnsentOwner? = nil) {
        self.id = id
        self.earlier = earlier
        self.text = text
        self.reason = reason
        self.code = code
        self.tryAgainAt = tryAgainAt
        self.owner = owner
    }

    /// Every id it was sent under.
    public var ids: [String] { (earlier ?? []) + [id] }

    /// The backend's code for a message refused at the member's daily spending limit.
    public static let dailyLimit = "daily_limit"

    /// Sending it again cannot help while today's spending limit is reached.
    public var canTryAgain: Bool { code != Self.dailyLimit }

    /// From the family's new day on, the limit no longer holds: the message can be sent again, and what happened stays
    /// behind "What happened". True when it changed. One kept without a time (by an older version) is let go at once:
    /// the backend says again when the limit still holds.
    public mutating func liftLimit(at now: Date) -> Bool {
        guard code == Self.dailyLimit, (tryAgainAt ?? .distantPast) <= now else { return false }
        (code, tryAgainAt) = (nil, nil)
        return true
    }
}

/// Whose unsent messages they are: one member at one home server (MAR-205). A message is only ever shown to the member
/// who wrote it, also after the phone was refused and paired again.
public struct UnsentOwner: Codable, Equatable, Sendable {
    public var address: URL
    /// Nil for an older backend that does not say: then nobody can be told to be the same member.
    public var member: String?

    public init(address: URL, member: String?) {
        self.address = address
        self.member = member
    }

    /// Whether `other` is surely the same member at the same home server.
    func isSurely(_ other: UnsentOwner?) -> Bool {
        guard let other, member != nil else { return false }
        return self == other
    }
}

extension UnsentStore {
    /// A member paired: only their own messages are kept. Those of anyone else, and those whose writer is not known,
    /// go (MAR-98, MAR-205).
    public func keep(onlyOf owner: UnsentOwner) {
        let kept = load()
        let theirs = kept.filter { owner.isSurely($0.owner) }
        if theirs != kept { save(theirs) }
    }
}

extension UnsentStore {
    /// The paired member's store opens: messages kept before messages were marked are theirs, as they were before.
    public func claim(for owner: UnsentOwner) {
        let kept = load()
        let marked = kept.map { message in
            var marked = message
            if marked.owner == nil { marked.owner = owner }
            return marked
        }
        if marked != kept { save(marked) }
    }
}

/// The unsent messages of one member, in a store that may still hold another's (MAR-205): each message saved is marked
/// as theirs, and only theirs are given. One kept before messages were marked belongs to whoever is paired, as before.
public struct OwnedUnsentStore: UnsentStore {
    public let owner: UnsentOwner
    private let store: any UnsentStore

    public init(_ store: any UnsentStore, owner: UnsentOwner) {
        self.store = store
        self.owner = owner
    }

    public func load() -> [UnsentMessage] {
        store.load().compactMap { message in
            guard message.owner == nil || message.owner == owner else { return nil }
            var mine = message
            mine.owner = owner
            return mine
        }
    }

    public func save(_ messages: [UnsentMessage]) {
        store.save(messages.map { message in
            var mine = message
            mine.owner = owner
            return mine
        })
    }
}

/// Where unsent messages are kept between launches.
public protocol UnsentStore: Sendable {
    func load() -> [UnsentMessage]
    func save(_ messages: [UnsentMessage])
}

/// Unsent messages in UserDefaults. They are the member's own words, not a secret; the token never goes here.
public struct UserDefaultsUnsentStore: UnsentStore, @unchecked Sendable {
    public static let key = "marcel.unsent"
    private let defaults: UserDefaults

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    public func load() -> [UnsentMessage] {
        guard let data = defaults.data(forKey: Self.key) else { return [] }
        return (try? JSONDecoder().decode([UnsentMessage].self, from: data)) ?? []
    }

    public func save(_ messages: [UnsentMessage]) {
        guard let data = try? JSONEncoder().encode(messages) else { return }
        defaults.set(data, forKey: Self.key)
    }
}

/// Unsent messages in memory only, for the demo and for tests.
public final class MemoryUnsentStore: UnsentStore, @unchecked Sendable {
    private let lock = NSLock()
    private var kept: [UnsentMessage]

    public init(_ messages: [UnsentMessage] = []) {
        kept = messages
    }

    public func load() -> [UnsentMessage] { lock.withLock { kept } }
    public func save(_ messages: [UnsentMessage]) { lock.withLock { kept = messages } }
}
