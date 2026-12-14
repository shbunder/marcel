import Foundation

/// What the backend gives for a pairing link's one-time code: the app token this phone uses from then on, and the
/// member's assistant (nil from an older backend that does not say).
public struct PairingAnswer: Equatable, Sendable {
    public var token: String
    public var assistant: Assistant?

    public init(token: String, assistant: Assistant? = nil) {
        self.token = token
        self.assistant = assistant
    }
}

/// Trades a pairing link's one-time code for the app token and the member's assistant.
public protocol PairingService: Sendable {
    func answer(for link: PairingLink) async throws -> PairingAnswer
}

/// The real one: `POST <backend>/pair` with the link's code; the backend answers with the app token, once.
public struct BackendPairingService: PairingService {
    private let session: URLSession

    public init(session: URLSession = .shared) {
        self.session = session
    }

    public func answer(for link: PairingLink) async throws -> PairingAnswer {
        var request = URLRequest(url: link.backend.appending(path: "pair"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(["code": link.code])
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw PairingError.unreachable
        }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        switch status {
        case 200:
            struct Paired: Decodable { var token: String }
            guard let paired = try? JSONDecoder().decode(Paired.self, from: data) else {
                throw PairingError.refused(status)
            }
            return PairingAnswer(token: paired.token, assistant: Assistant.read(from: data))
        case 404: throw PairingError.linkNoLongerWorks
        default: throw PairingError.refused(status)
        }
    }
}

/// Why pairing did not work, in one plain sentence for the welcome screen.
public enum PairingError: Error, LocalizedError, Equatable {
    /// The code was used before, is older than a day, or was never given out.
    case linkNoLongerWorks
    case unreachable
    case refused(Int)

    public var errorDescription: String? {
        switch self {
        case .linkNoLongerWorks: "This link no longer works. Ask for a new one."
        case .unreachable: "Marcel could not be reached. Check that this phone is online, then try again."
        case .refused(let status): "Marcel's server could not pair this phone (error \(status)). Try again later."
        }
    }
}

/// Whether this phone is paired, and how it gets paired: the link is read, its code is traded for a token, the
/// token goes to the token store and the backend's address to the backend store.
public struct Pairing: Sendable {
    private let service: any PairingService
    private let tokens: any TokenStore
    private let backends: any PairedBackendStore
    private let clock: @Sendable () -> Date

    public init(service: any PairingService, tokens: any TokenStore = KeychainTokenStore(),
                backends: any PairedBackendStore = UserDefaultsPairedBackendStore(),
                clock: @escaping @Sendable () -> Date = Date.init) {
        self.service = service
        self.tokens = tokens
        self.backends = backends
        self.clock = clock
    }

    /// Where the app token is, for the transport.
    public var tokenStore: any TokenStore { tokens }

    /// "Disconnect this phone", or the backend no longer knows it: the token and the address are forgotten.
    public func forget() {
        // A token the Keychain will not delete is useless without its address, which is cleared either way.
        try? tokens.delete()
        backends.clear()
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
        let answer = try await service.answer(for: link)
        // The token first: an address is only remembered once its token is safely kept.
        try tokens.save(answer.token)
        let backend = PairedBackend(address: link.backend, pairedAt: clock(), assistant: answer.assistant)
        try backends.save(backend)
        return backend
    }

    /// Keeps the assistant's current name with the pairing, so it shows at once after a restart. Does nothing when
    /// the phone is not paired.
    public func remember(_ assistant: Assistant) {
        guard var backend = backends.load(), backend.assistant != assistant else { return }
        backend.assistant = assistant
        // Only the name shown at the next start is at stake; the next load of the conversation brings it again.
        try? backends.save(backend)
    }
}
