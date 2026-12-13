import Foundation

/// The real transport: speaks AG-UI to marcel-agent over HTTP, with the phone's app token.
///
/// - `send` posts one turn to `POST /agent` and reads its server-sent events as they arrive.
/// - When the connection breaks before the turn is over, it asks for the turn again with `GET /agent`, which replays
///   it from its first event, and follows it to its end. The replay is checked to be this turn (same run id): when
///   the latest turn is an earlier one, the message never arrived.
/// - `conversation` loads `GET /conversation?limit=50`.
public struct BackendTransport: ChatTransport {
    public let address: URL
    private let tokens: any TokenStore
    private let session: URLSession
    private let retryDelays: [Duration]

    /// How long to wait before each try to get a broken turn back: about half a minute in all.
    public static let retryDelays: [Duration] = [.seconds(1), .seconds(2), .seconds(4), .seconds(8), .seconds(15)]
    /// Every message goes to the member's one conversation; the backend names it, this name is not used.
    static let thread = "from-the-app"
    /// The backend sends a sign of life (`: still working`) every 15 seconds while a tool runs, so this long without
    /// any line at all means the connection is dead: the turn is fetched again.
    static let quietLimit: TimeInterval = 45

    public init(address: URL, tokens: any TokenStore, session: URLSession = .shared,
                retryDelays: [Duration] = BackendTransport.retryDelays) {
        self.address = address
        self.tokens = tokens
        self.session = session
        self.retryDelays = retryDelays
    }

    // MARK: The conversation so far

    public func conversation() async throws -> Conversation {
        var request = try request("conversation")
        request.url = request.url?.appending(queryItems: [URLQueryItem(name: "limit", value: "50")])
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw TransportError.unreachable
        }
        switch Self.status(response) {
        case 200: return try ConversationHistory.conversation(from: data)
        case 401: throw TransportError.signedOut
        case let status: throw TransportError.refused(status)
        }
    }

    // MARK: A turn

    public func send(_ text: String) -> AsyncThrowingStream<TurnUpdate, Error> {
        stream { yield in try await turn(text, yield) }
    }

    public func follow() -> AsyncThrowingStream<TurnUpdate, Error> {
        stream { yield in
            guard try await catchUp(runId: nil, yield) == .ended else { return }
            try await reconnect(runId: nil, yield)
        }
    }

    private typealias Yield = @Sendable (TurnUpdate) -> Void

    private enum Heard: Equatable {
        /// The turn is over.
        case ended
        /// The connection stopped before the turn was over.
        case broken
        /// There is no turn to follow.
        case nothing
    }

    private func turn(_ text: String, _ yield: Yield) async throws {
        let runId = UUID().uuidString
        var request = try request("agent", method: "POST")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: [
            "threadId": Self.thread,
            "runId": runId,
            "messages": [["id": UUID().uuidString, "role": "user", "content": text]],
            "tools": [Any](),
            "context": [Any](),
        ])
        do {
            let (bytes, response) = try await session.bytes(for: request)
            switch Self.status(response) {
            case 200: if try await read(bytes, runId: runId, yield) == .ended { return }
            case 401: throw TransportError.signedOut
            case 409: throw TransportError.busy
            case let status: throw TransportError.refused(status)
            }
        } catch let error as URLError where error.code != .cancelled {
            // Broken before or during the answer; the message may well have arrived. Find out below.
        }
        try await reconnect(runId: runId, yield)
    }

    /// Tries to get the turn back, once per delay, until it is followed to its end.
    private func reconnect(runId: String?, _ yield: Yield) async throws {
        for delay in retryDelays {
            yield(.reconnecting)
            try await Task.sleep(for: delay)
            switch try await catchUp(runId: runId, yield) {
            case .ended: return
            case .nothing: if runId == nil { return } else { throw TransportError.lost }
            case .broken: continue
            }
        }
        throw TransportError.unreachable
    }

    /// `GET /agent` once: the latest turn, from its first event.
    private func catchUp(runId: String?, _ yield: Yield) async throws -> Heard {
        do {
            let (bytes, response) = try await session.bytes(for: request("agent"))
            switch Self.status(response) {
            case 200: return try await read(bytes, runId: runId, yield)
            case 204: return .nothing
            case 401: throw TransportError.signedOut
            case let status: throw TransportError.refused(status)
            }
        } catch let error as URLError where error.code != .cancelled {
            return .broken
        }
    }

    /// Reads a turn's events, giving the whole reply so far after each one.
    private func read(_ bytes: URLSession.AsyncBytes, runId: String?, _ yield: Yield) async throws -> Heard {
        var reply = Reply()
        do {
            for try await line in bytes.lines {
                guard let event = AGUIEvent(line: line) else { continue }
                reply.apply(event)
                if let runId, let heard = reply.runId, heard != runId { throw TransportError.notDelivered }
                yield(.reply(reply))
                if reply.outcome != nil { return .ended }
            }
        } catch let error as URLError where error.code != .cancelled {
            return .broken
        }
        return .broken
    }

    // MARK: Requests

    private func request(_ path: String, method: String = "GET") throws -> URLRequest {
        guard let token = try? tokens.token() else { throw TransportError.signedOut }
        var request = URLRequest(url: address.appending(path: path), timeoutInterval: Self.quietLimit)
        request.httpMethod = method
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        return request
    }

    private static func status(_ response: URLResponse) -> Int {
        (response as? HTTPURLResponse)?.statusCode ?? 0
    }

    private func stream(_ body: @escaping @Sendable (_ yield: @escaping Yield) async throws -> Void)
        -> AsyncThrowingStream<TurnUpdate, Error> {
        AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    try await body { continuation.yield($0) }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }
}
