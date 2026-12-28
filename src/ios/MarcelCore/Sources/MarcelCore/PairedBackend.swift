import Foundation

/// What pairing leaves behind besides the token: which backend this phone talks to. Not secret.
public struct PairedBackend: Codable, Equatable, Sendable {
    public var address: URL
    /// When this phone was paired. Nil for a pairing kept before this was recorded.
    public var pairedAt: Date?
    /// The member's assistant as last heard from the backend. Nil for an older backend, or a pairing kept before this
    /// was recorded.
    public var assistant: Assistant?
    /// The member's id at the home server. Nil for an older backend, or a pairing kept before this was recorded.
    public var member: String?

    public init(address: URL, pairedAt: Date? = nil, assistant: Assistant? = nil, member: String? = nil) {
        self.address = address
        self.pairedAt = pairedAt
        self.assistant = assistant
        self.member = member
    }

    /// Whose unsent messages this pairing may see: this member at this home server (MAR-205).
    public var owner: UnsentOwner { UnsentOwner(address: address, member: member) }

    /// The assistant's name, Marcel when the backend never said.
    public var assistantName: String { (assistant ?? .marcel).name }
}

public protocol PairedBackendStore: Sendable {
    func load() -> PairedBackend?
    func save(_ backend: PairedBackend) throws
    func clear()
}

/// Keeps `PairedBackend` in UserDefaults. The token never goes here; it is in the Keychain.
public struct UserDefaultsPairedBackendStore: PairedBackendStore, @unchecked Sendable {
    public static let key = "marcel.pairedBackend"
    private let defaults: UserDefaults

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    public func load() -> PairedBackend? {
        guard let data = defaults.data(forKey: Self.key) else { return nil }
        return try? JSONDecoder().decode(PairedBackend.self, from: data)
    }

    public func save(_ backend: PairedBackend) throws {
        defaults.set(try JSONEncoder().encode(backend), forKey: Self.key)
    }

    public func clear() {
        defaults.removeObject(forKey: Self.key)
    }
}
