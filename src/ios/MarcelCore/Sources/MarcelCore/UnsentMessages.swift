import Foundation

/// A message of the member that Marcel did not answer. The backend keeps nothing of a failed turn, so the phone keeps
/// it until it is sent again or dismissed (ADR-015).
public struct UnsentMessage: Codable, Equatable, Identifiable, Sendable {
    public var id: String
    public var text: String
    /// Why it was not answered, in plain words: the backend's sentence, or the app's when the connection failed.
    public var reason: String
    /// The backend's code (`took_too_long`, `daily_limit`, `failed`); nil when the connection failed.
    public var code: String?

    public init(id: String = UUID().uuidString, text: String, reason: String, code: String? = nil) {
        self.id = id
        self.text = text
        self.reason = reason
        self.code = code
    }

    /// Sending it again cannot help when today's spending limit is reached.
    public var canTryAgain: Bool { code != "daily_limit" }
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
