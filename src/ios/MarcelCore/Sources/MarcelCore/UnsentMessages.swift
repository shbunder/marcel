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

    public init(id: String = UUID().uuidString, text: String, reason: String, code: String? = nil,
                earlier: [String]? = nil) {
        self.id = id
        self.earlier = earlier
        self.text = text
        self.reason = reason
        self.code = code
    }

    /// Every id it was sent under.
    public var ids: [String] { (earlier ?? []) + [id] }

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

/// The unsent messages of each side chat, by the side chat's id (ADR-025). Each side chat keeps its own, as the
/// conversation does; disconnecting forgets them all.
public protocol SideUnsentStores: Sendable {
    func store(for id: String) -> any UnsentStore
    /// Forgets the unsent messages of every side chat.
    func forgetAll()
}

/// The side chats' unsent messages in one UserDefaults entry: a dictionary from the side chat's id to its messages.
public struct UserDefaultsSideUnsentStores: SideUnsentStores, @unchecked Sendable {
    public static let key = "marcel.unsent.sides"
    private let defaults: UserDefaults

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    public func store(for id: String) -> any UnsentStore {
        Side(id: id, owner: self)
    }

    public func forgetAll() {
        defaults.removeObject(forKey: Self.key)
    }

    /// One side chat's messages, within the entry of all of them.
    private struct Side: UnsentStore {
        let id: String
        let owner: UserDefaultsSideUnsentStores

        func load() -> [UnsentMessage] { owner.all()[id] ?? [] }

        func save(_ messages: [UnsentMessage]) {
            var kept = owner.all()
            kept[id] = messages.isEmpty ? nil : messages
            guard let data = try? JSONEncoder().encode(kept) else { return }
            owner.defaults.set(data, forKey: UserDefaultsSideUnsentStores.key)
        }
    }

    fileprivate func all() -> [String: [UnsentMessage]] {
        guard let data = defaults.data(forKey: Self.key) else { return [:] }
        return (try? JSONDecoder().decode([String: [UnsentMessage]].self, from: data)) ?? [:]
    }
}

/// The side chats' unsent messages in memory only, for the demo and for tests.
public final class MemorySideUnsentStores: SideUnsentStores, @unchecked Sendable {
    private let lock = NSLock()
    private var stores: [String: MemoryUnsentStore] = [:]

    public init() {}

    public func store(for id: String) -> any UnsentStore {
        lock.withLock {
            if let existing = stores[id] { return existing }
            let made = MemoryUnsentStore()
            stores[id] = made
            return made
        }
    }

    public func forgetAll() {
        lock.withLock { stores = [:] }
    }
}
