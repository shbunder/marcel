import Foundation

/// The requests of the connection screens. The screens know only this; behind it is marcel-agent, which relays
/// them to the family's connection service for this member, or a stand-in.
public protocol ConnectionsClient: Sendable {
    /// The member's connections, with the state of each, in the order the service gives.
    func connections() async throws -> [Connection]
    /// Signs in with these values, one per field shown. Answers the connection as it now is.
    func signIn(_ id: String, values: [String: String]) async throws -> Connection
    /// Switches the connection off; `forget` also asks to forget what was learned from it.
    func switchOff(_ id: String, forget: Bool) async throws -> Connection
    /// Adds, renames or removes one of the member's entries in a list of the connection. Answers the connection as it
    /// now is.
    func change(_ id: String, list: String, _ change: EntryChange) async throws -> Connection
}

/// A change to one of the member's entries in a connection's list (src/kit/README.md, "The connection screens").
public enum EntryChange: Equatable, Sendable {
    /// A new entry, with its name and value. The service checks the value first and may refuse it (422).
    case add(name: String, value: String)
    /// A new name; the value stays.
    case rename(entry: String, name: String)
    case remove(entry: String)
}

/// Why a connection request did not work.
public enum ConnectionsError: Error, Equatable, Sendable {
    /// The backend no longer knows this phone's token. The app goes back to the welcome screen.
    case signedOut
    /// The home server, or the connection service behind it, could not be reached (503, or no network).
    case outOfReach
    /// The service did not accept the sign-in or the entry (422), with its sentence.
    case refused(String)
    /// Any other refusal (400, 403, 404), with the answer's sentence.
    case error(String)
    /// An answer the app cannot read, or a status it does not expect.
    case unexpected(Int)

    /// What the member reads.
    public var sentence: String {
        switch self {
        case .signedOut: TransportError.signedOut.sentence(assistant: Assistant.marcel.name)
        case .outOfReach:
            String(localized: "Your family's Marcel at home is out of reach. Try again in a moment.", bundle: .module)
        case .refused(let sentence), .error(let sentence): sentence
        case .unexpected(let status): TransportError.refused(status).sentence(assistant: Assistant.marcel.name)
        }
    }
}

/// The real client: marcel-agent's `/connections` requests, with the phone's app token.
///
/// What a member types to sign in is sent once, in the request body, and kept nowhere: not logged, not stored, and
/// the default session is ephemeral, so nothing of a request or answer is written to disk.
public struct BackendConnections: ConnectionsClient {
    public let address: URL
    private let tokens: any TokenSource
    let session: URLSession

    /// marcel-agent gives the service 20 seconds, then answers 503 itself.
    static let wait: TimeInterval = 30

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral)) {
        self.address = address
        self.tokens = tokens
        self.session = session
    }

    public func connections() async throws -> [Connection] {
        try await ask(request(), read: Connection.list(from:))
    }

    public func signIn(_ id: String, values: [String: String]) async throws -> Connection {
        let body = try JSONSerialization.data(withJSONObject: ["values": values])
        return try await ask(request(id, "sign-in", body: body), read: Connection.one(from:))
    }

    public func switchOff(_ id: String, forget: Bool) async throws -> Connection {
        // `{}` means do not forget (src/kit/README.md).
        let said: [String: Bool] = forget ? ["forget": true] : [:]
        let body = try JSONSerialization.data(withJSONObject: said)
        return try await ask(request(id, "switch-off", body: body), read: Connection.one(from:))
    }

    public func change(_ id: String, list: String, _ change: EntryChange) async throws -> Connection {
        let parts: [String]
        let said: [String: String]
        switch change {
        case .add(let name, let value): (parts, said) = (["entries"], ["name": name, "value": value])
        case .rename(let entry, let name): (parts, said) = (["entries", entry, "rename"], ["name": name])
        case .remove(let entry): (parts, said) = (["entries", entry, "remove"], [:])
        }
        let body = try JSONSerialization.data(withJSONObject: said)
        return try await ask(request(id, ["lists", list] + parts, body: body), read: Connection.one(from:))
    }

    private func request(_ id: String? = nil, _ action: String? = nil, body: Data? = nil) throws -> URLRequest {
        try request(id, action.map { [$0] } ?? [], body: body)
    }

    /// `parts` after the connection's id: each name one path part, as the id is.
    private func request(_ id: String?, _ parts: [String], body: Data?) throws -> URLRequest {
        let token: String?
        // A Keychain that cannot be read just now: as out of reach, tried again later (MAR-205).
        do { token = try tokens.appToken() } catch { throw ConnectionsError.outOfReach }
        guard let token else { throw ConnectionsError.signedOut }
        var url = address.appending(path: "connections")
        if let id {
            // One path part, whatever the id holds: a slash in it is sent as %2F.
            url = url.appending(component: id)
            for part in parts { url = url.appending(component: part) }
        }
        var request = URLRequest(url: url, timeoutInterval: Self.wait)
        request.sayLanguage()
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = body
        }
        return request
    }

    private func ask<T>(_ request: URLRequest, read: (Data) throws -> T) async throws -> T {
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw ConnectionsError.outOfReach
        }
        // The tunnel's error page, and marcel-agent's own 503 for a connection service that does not answer.
        if HomeServer.outOfReach(response) { throw ConnectionsError.outOfReach }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        switch status {
        case 200:
            guard let answer = try? read(data) else { throw ConnectionsError.unexpected(status) }
            return answer
        case 401: throw ConnectionsError.signedOut
        case 503: throw ConnectionsError.outOfReach
        case 422: throw Self.sentence(data, "refused").map(ConnectionsError.refused) ?? .unexpected(status)
        default: throw Self.sentence(data, "error").map(ConnectionsError.error) ?? .unexpected(status)
        }
    }

    /// The sentence of an answer like `{"error": "..."}`, or nil.
    private static func sentence(_ data: Data, _ key: String) -> String? {
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let sentence = object[key] as? String, !sentence.isEmpty else { return nil }
        return sentence
    }
}
