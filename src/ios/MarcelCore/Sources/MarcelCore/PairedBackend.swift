import Foundation

/// What pairing leaves behind besides the token: which backend this phone talks to. Not secret.
public struct PairedBackend: Codable, Equatable, Sendable {
    public var address: URL
    /// When this phone was paired. Nil for a pairing kept before this was recorded.
    public var pairedAt: Date?

    public init(address: URL, pairedAt: Date? = nil) {
        self.address = address
        self.pairedAt = pairedAt
    }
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
