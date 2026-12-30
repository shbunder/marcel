import Foundation

/// What the backend gives for a pairing link's one-time code: the app token this phone uses from then on, and the
/// member's assistant (nil from an older backend that does not say).
public struct PairingAnswer: Equatable, Sendable {
    public var token: String
    public var assistant: Assistant?
    /// The member's id at the home server, nil from an older backend that does not say. It tells whether the member who
    /// pairs is the one whose unsent messages the phone still keeps (MAR-205).
    public var member: String?

    public init(token: String, assistant: Assistant? = nil, member: String? = nil) {
        self.token = token
        self.assistant = assistant
        self.member = member
    }
}

/// Trades a pairing link's one-time code for the app token and the member's assistant.
public protocol PairingService: Sendable {
    func answer(for link: PairingLink) async throws -> PairingAnswer
}

/// The real one: `POST <backend>/pair` with the link's code; the backend answers with the app token, once.
public struct BackendPairingService: PairingService {
    let session: URLSession

    /// The session is ephemeral, as every client's: nothing of a request or an answer is written to disk (MAR-205).
    public init(session: URLSession = URLSession(configuration: .ephemeral)) {
        self.session = session
    }

    public func answer(for link: PairingLink) async throws -> PairingAnswer {
        var request = URLRequest(url: link.backend.appending(path: "pair"))
        request.sayLanguage()
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(["code": link.code])
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw PairingError.unreachable
        }
        if HomeServer.outOfReach(response) { throw PairingError.unreachable }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        switch status {
        case 200:
            struct Paired: Decodable {
                struct Member: Decodable { var id: String }
                var token: String
                var member: Member?
            }
            guard let paired = try? JSONDecoder().decode(Paired.self, from: data) else {
                throw PairingError.refused(status)
            }
            return PairingAnswer(token: paired.token, assistant: Assistant.read(from: data), member: paired.member?.id)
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
        case .linkNoLongerWorks: String(localized: "This link no longer works. Ask for a new one.", bundle: .module)
        case .unreachable:
            String(localized: "Marcel could not be reached. Check that this phone is online, then try again.",
                   bundle: .module)
        // The status as plain digits: a number would be written "1.234" in Dutch.
        case .refused(let status):
            String(localized: "Marcel's server could not pair this phone (error \(String(status))). Try again later.",
                   bundle: .module)
        }
    }
}

/// Whether this phone is paired, and how it gets paired: the link is read, its code is traded for a token, the
/// token goes to the token store and the backend's address to the backend store.
public struct Pairing: Sendable {
    private let service: any PairingService
    private let tokens: any TokenStore
    private let backends: any PairedBackendStore
    private let widget: any WidgetShelf
    private let clock: @Sendable () -> Date

    /// `widget` is where the home-screen widget reads the assistant's name and avatar (APP-WIDGET).
    public init(service: any PairingService, tokens: any TokenStore = KeychainTokenStore(),
                backends: any PairedBackendStore = UserDefaultsPairedBackendStore(),
                widget: any WidgetShelf = NoWidgetShelf(),
                clock: @escaping @Sendable () -> Date = Date.init) {
        self.service = service
        self.tokens = tokens
        self.backends = backends
        self.widget = widget
        self.clock = clock
    }

    /// The app token for requests to this backend: given only while the phone is still paired as it was then. After
    /// disconnecting there is none, and the token of a later pairing is never given, so it cannot go to the server of
    /// an earlier one (MAR-118).
    func tokens(for backend: PairedBackend) -> any TokenSource {
        PairingTokens(paired: backend, tokens: tokens, backends: backends)
    }

    /// "Disconnect this phone", or the backend no longer knows it: the token and the address are forgotten.
    public func forget() {
        // A token the Keychain will not delete is useless without its address, which is cleared either way.
        try? tokens.delete()
        backends.clear()
        widget.save(nil)
    }

    /// Brings the widget's card in line with the pairing, on start: a phone paired by a version without the widget
    /// gets its card, and an unpaired phone loses a card left over.
    public func shareWithWidget() {
        widget.save(backend.map(WidgetCard.init))
    }

    /// The backend this phone is paired with, or nil. An address without its token does not count: without the
    /// token nothing can be asked of the backend. A Keychain that cannot be read just now does not unpair the phone:
    /// the token is asked for again with each request (MAR-205).
    public var backend: PairedBackend? {
        guard let backend = backends.load() else { return nil }
        do {
            guard try tokens.token() != nil else { return nil }
        } catch {}
        return backend
    }

    /// Pairs with what was scanned or pasted. Throws `PairingLinkError` when it is not a pairing link, and
    /// whatever the service or the token store throws; the phone is then left unpaired.
    @discardableResult
    public func pair(_ text: String) async throws -> PairedBackend {
        let link = try PairingLink(text)
        let answer = try await service.answer(for: link)
        // An earlier address goes before the new token comes, so that the two are never kept together.
        backends.clear()
        // Then the token: an address is only remembered once its token is safely kept.
        try tokens.save(answer.token)
        let backend = PairedBackend(address: link.backend, pairedAt: clock(), assistant: answer.assistant,
                                    member: answer.member)
        try backends.save(backend)
        widget.save(WidgetCard(backend))
        return backend
    }

    /// Keeps the assistant's current name with the pairing, so it shows at once after a restart. Does nothing when
    /// the phone is not paired.
    public func remember(_ assistant: Assistant) {
        guard var backend = backends.load(), backend.assistant != assistant else { return }
        backend.assistant = assistant
        // Only the name shown at the next start is at stake; the next load of the conversation brings it again.
        try? backends.save(backend)
        widget.save(WidgetCard(backend))
    }
}

/// Everything that sends requests with the app token is made here, each for one pairing, so that
/// none of them can be given the token of another (MAR-118).
extension Pairing {
    public func transport(for backend: PairedBackend, session: URLSession = URLSession(configuration: .ephemeral),
                          retryDelays: [Duration] = BackendTransport.retryDelays,
                          phone: (any PhoneAnswering)? = nil) -> BackendTransport {
        BackendTransport(address: backend.address, tokens: tokens(for: backend), session: session,
                         retryDelays: retryDelays, phone: phone)
    }

    public func connections(for backend: PairedBackend, session: URLSession = URLSession(configuration: .ephemeral))
        -> BackendConnections {
        BackendConnections(address: backend.address, tokens: tokens(for: backend), session: session)
    }

    public func sideChats(for backend: PairedBackend, session: URLSession = URLSession(configuration: .ephemeral))
        -> BackendSideChats {
        BackendSideChats(address: backend.address, tokens: tokens(for: backend), session: session)
    }

    public func assistant(for backend: PairedBackend, session: URLSession = URLSession(configuration: .ephemeral))
        -> BackendAssistant {
        BackendAssistant(address: backend.address, tokens: tokens(for: backend), session: session)
    }

    public func push(for backend: PairedBackend, session: URLSession = URLSession(configuration: .ephemeral))
        -> BackendPush {
        BackendPush(address: backend.address, tokens: tokens(for: backend), session: session)
    }

    /// Where this phone's Live Activity tokens go (MAR-372), for Marcel in the Dynamic Island while the app is closed.
    public func island(for backend: PairedBackend, session: URLSession = URLSession(configuration: .ephemeral))
        -> BackendIsland {
        BackendIsland(address: backend.address, tokens: tokens(for: backend), session: session)
    }
}

/// The app token of one pairing, for as long as that pairing lasts.
private struct PairingTokens: TokenSource {
    let paired: PairedBackend
    let tokens: any TokenStore
    let backends: any PairedBackendStore

    func token() throws -> String? {
        // The token first, then whether the pairing still holds: the other way round, a new pairing could come between
        // the two and its token would be given.
        let token = try tokens.token()
        // The assistant may have changed; the address and the moment of pairing say which pairing it is.
        guard let now = backends.load(), now.address == paired.address, now.pairedAt == paired.pairedAt else {
            return nil
        }
        return token
    }
}
