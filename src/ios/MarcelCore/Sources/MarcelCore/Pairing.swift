import Foundation

/// Trades a pairing link's one-time code for the app token this phone uses from then on.
public protocol PairingService: Sendable {
    func token(for link: PairingLink) async throws -> String
}

/// A stand-in until the app calls the backend: accepts any well-formed link without a network call.
public struct StandInPairingService: PairingService {
    public init() {}

    public func token(for link: PairingLink) async throws -> String { "stand-in-token" }
}

/// Whether this phone is paired, and how it gets paired: the link is read, its code is traded for a token, the
/// token goes to the token store and the backend's address to the backend store.
public struct Pairing: Sendable {
    private let service: any PairingService
    private let tokens: any TokenStore
    private let backends: any PairedBackendStore

    public init(service: any PairingService, tokens: any TokenStore = KeychainTokenStore(),
                backends: any PairedBackendStore = UserDefaultsPairedBackendStore()) {
        self.service = service
        self.tokens = tokens
        self.backends = backends
    }

    /// The backend this phone is paired with, or nil. An address without its token does not count: without the
    /// token nothing can be asked of the backend.
    public var backend: PairedBackend? {
        guard let backend = backends.load(), (try? tokens.token()) != nil else { return nil }
        return backend
    }

    /// Pairs with what was scanned or pasted. Throws `PairingLinkError` when it is not a pairing link, and
    /// whatever the service or the token store throws; the phone is then left unpaired.
    @discardableResult
    public func pair(_ text: String) async throws -> PairedBackend {
        let link = try PairingLink(text)
        let token = try await service.token(for: link)
        // The token first: an address is only remembered once its token is safely kept.
        try tokens.save(token)
        let backend = PairedBackend(address: link.backend)
        try backends.save(backend)
        return backend
    }
}
