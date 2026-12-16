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
    /// Answers what Marcel asks the phone itself (LOC-1). Without it, a turn that asks ends with the question.
    private let phone: (any PhoneAnswering)?

    /// How long to wait before each try to get a broken turn back: about half a minute in all.
    public static let retryDelays: [Duration] = [.seconds(1), .seconds(2), .seconds(4), .seconds(8), .seconds(15)]
    /// Every message goes to the member's one conversation; the backend names it, this name is not used.
    static let thread = "from-the-app"
    /// The backend sends a sign of life (`: still working`) every 15 seconds while a tool runs, so this long without
    /// any line at all means the connection is dead: the turn is fetched again.
    static let quietLimit: TimeInterval = 45

    /// How often one message may go back and forth with the phone's answers before the turn is left as it is.
    static let mostRoundsWithThePhone = 3

    public init(address: URL, tokens: any TokenStore, session: URLSession = .shared,
                retryDelays: [Duration] = BackendTransport.retryDelays, phone: (any PhoneAnswering)? = nil) {
        self.address = address
        self.tokens = tokens
        self.session = session
        self.retryDelays = retryDelays
        self.phone = phone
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
            guard try await catchUp(runId: nil, yield).0 == .ended else { return }
            try await reconnect(runId: nil, yield)
        }
    }

    public func seen(_ runId: String) async {
        guard var request = try? request("agent/seen", method: "POST") else { return }
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["runId": runId])
        _ = try? await session.data(for: request)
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
        var messages: [[String: Any]] = [["id": UUID().uuidString, "role": "user", "content": text]]
        var reply = Reply()
        var rounds = 0
        while true {
            reply = try await post(messages, after: reply, yield)
            let questions = reply.questionsForThePhone
            guard let phone, !questions.isEmpty else { return }
            // Held back while the phone was to answer; past the last round, the turn is left as it ended.
            guard rounds < Self.mostRoundsWithThePhone else { return yield(.reply(reply)) }
            rounds += 1
            yield(.askingThePhone)
            // Marcel asked the phone: answer, and post the answers as the next turn, which carries the reply on.
            messages = []
            for question in questions {
                let answer = await phone.answer(question)
                messages.append(["id": UUID().uuidString, "role": "tool", "toolCallId": question.id,
                                 "content": answer.json])
            }
            reply.carryingOn()
        }
    }

    /// Posts one turn and follows it to its end, going on from `earlier`. Gives the reply as it ended.
    private func post(_ messages: [[String: Any]], after earlier: Reply, _ yield: Yield) async throws -> Reply {
        let runId = UUID().uuidString
        var request = try request("agent", method: "POST")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: [
            "threadId": Self.thread,
            "runId": runId,
            "messages": messages,
            "tools": [Any](),
            "context": [Any](),
        ])
        do {
            let (bytes, response) = try await session.bytes(for: request)
            switch Self.status(response) {
            case 200:
                let (heard, reply) = try await read(bytes, runId: runId, from: earlier, yield)
                if heard == .ended { return reply }
            case 401: throw TransportError.signedOut
            case 409: throw TransportError.busy
            case let status: throw TransportError.refused(status)
            }
        } catch let error as URLError where error.code != .cancelled {
            // Broken before or during the answer; the message may well have arrived. Find out below.
        }
        return try await reconnect(runId: runId, yield)
    }

    /// Tries to get the turn back, once per delay, until it is followed to its end. Gives the reply as it ended.
    @discardableResult
    private func reconnect(runId: String?, _ yield: Yield) async throws -> Reply {
        for delay in retryDelays {
            yield(.reconnecting)
            try await Task.sleep(for: delay)
            let (heard, reply) = try await catchUp(runId: runId, yield)
            switch heard {
            case .ended: return reply
            case .nothing: if runId == nil { return reply } else { throw TransportError.lost }
            case .broken: continue
            }
        }
        throw TransportError.unreachable
    }

    /// `GET /agent` once: the latest turn, from its first event.
    private func catchUp(runId: String?, _ yield: Yield) async throws -> (Heard, Reply) {
        do {
            let (bytes, response) = try await session.bytes(for: request("agent"))
            switch Self.status(response) {
            case 200: return try await read(bytes, runId: runId, from: Reply(), yield)
            case 204: return (.nothing, Reply())
            case 401: throw TransportError.signedOut
            case let status: throw TransportError.refused(status)
            }
        } catch let error as URLError where error.code != .cancelled {
            return (.broken, Reply())
        }
    }

    /// Reads a turn's events, giving the whole reply so far after each one. A turn that ends waiting for the phone's
    /// answer is not given as ended: the member sees one reply, carried on once the phone has answered.
    private func read(_ bytes: URLSession.AsyncBytes, runId: String?, from earlier: Reply, _ yield: Yield)
        async throws -> (Heard, Reply) {
        var reply = earlier
        do {
            for try await line in bytes.lines {
                guard let event = AGUIEvent(line: line) else { continue }
                reply.apply(event)
                if let runId, let heard = reply.runId, heard != runId { throw TransportError.notDelivered }
                let waitsForThePhone = phone != nil && !reply.questionsForThePhone.isEmpty
                if !waitsForThePhone { yield(.reply(reply)) }
                if reply.outcome != nil { return (.ended, reply) }
            }
        } catch let error as URLError where error.code != .cancelled {
            return (.broken, reply)
        }
        return (.broken, reply)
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
