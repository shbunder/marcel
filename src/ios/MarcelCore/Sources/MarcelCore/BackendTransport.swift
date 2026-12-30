import Foundation

/// The real transport: speaks AG-UI to marcel-agent over HTTP, with the phone's app token.
///
/// - `send` posts one turn to `POST /agent` and reads its server-sent events as they arrive.
/// - When the connection breaks before the turn is over, it asks for the turn again with `GET /agent`, which replays
///   it from its first event, and follows it to its end. The replay is checked to be this turn (same run id): when
///   the latest turn is an earlier one, the message never arrived.
/// - A message sent before is looked up in the conversation first (`lookUp`). When it waits there for the phone's
///   answer, the phone is asked again and only that answer is posted (MAR-113).
/// - `conversation` loads `GET /conversation?limit=50`; `earlier` loads the page before a given one, with `before=` (MAR-107);
///   `changes` asks what came after a change number, with `after=` (MAR-141).
/// - `liveChanges` keeps `GET /conversation/changes` open and gives each number it sends (MAR-160).
public struct BackendTransport: ConversationServer {
    public let address: URL
    private let tokens: any TokenSource
    let session: URLSession
    private let retryDelays: [Duration]
    /// Answers what Marcel asks the phone itself (LOC-1). Without it, a turn that asks ends with the question.
    private let phone: (any PhoneAnswering)?
    /// The side chat this transport speaks to, or nil for the member's one conversation (ADR-017).
    private var sideChatId: String?

    /// How long to wait before each try to get a broken turn back: about half a minute in all.
    public static let retryDelays: [Duration] = [.seconds(1), .seconds(2), .seconds(4), .seconds(8), .seconds(15)]
    /// Every message goes to the member's one conversation; the backend names it, this name is not used.
    static let thread = "from-the-app"
    /// The backend sends a sign of life (`: still working`) every 15 seconds while a tool runs, so this long without
    /// any line at all means the connection is dead: the turn is fetched again.
    static let quietLimit: TimeInterval = 45

    /// How many stored messages the app shows, and how many it looks through for a message sent before: the most the
    /// backend gives.
    public static let shownMessages = 50
    static let searchedMessages = 200

    /// How often one message may go back and forth with the phone's answers before the turn is left as it is.
    static let mostRoundsWithThePhone = 3

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral),
                retryDelays: [Duration] = BackendTransport.retryDelays, phone: (any PhoneAnswering)? = nil) {
        self.address = address
        self.tokens = tokens
        self.session = session
        self.retryDelays = retryDelays
        self.phone = phone
    }

    // MARK: The conversation so far

    /// The same transport for one of the member's side chats: its conversation and its turns go to its own addresses.
    public func sideChat(_ id: String) -> BackendTransport {
        var transport = self
        transport.sideChatId = id
        return transport
    }

    public func conversation() async throws -> Conversation { try await conversation(newest: Self.shownMessages) }

    public func earlier(before cursor: String) async throws -> Conversation {
        // A side chat is shown whole from its newest messages: the backend gives no page before them.
        if sideChatId != nil { return Conversation(messages: [], running: false) }
        return try await conversation(newest: Self.shownMessages, before: cursor)
    }

    public func has(_ ids: [String]) async throws -> Set<String> {
        let soFar = try await conversation(newest: Self.searchedMessages)
        return Set(soFar.messages.map(\.id)).intersection(ids).subtracting([soFar.waiting?.asked].compactMap(\.self))
    }

    public func changes(after mark: ConversationMark) async throws -> ConversationChanges {
        var query = [URLQueryItem(name: "after", value: String(mark.number))]
        if let entry = mark.entry { query.append(URLQueryItem(name: "after_entry", value: entry)) }
        return try ConversationHistory.changes(from: try await load(query))
    }

    private func conversation(newest limit: Int, before cursor: String? = nil) async throws -> Conversation {
        var query = [URLQueryItem(name: "limit", value: String(limit))]
        if let cursor { query.append(URLQueryItem(name: "before", value: cursor)) }
        let data = try await load(query)
        return cursor == nil ? try ConversationHistory.conversation(from: data) : try ConversationHistory.earlier(from: data)
    }

    /// `GET /conversation` with this query.
    private func load(_ query: [URLQueryItem]) async throws -> Data {
        var request = try request(conversationPath)
        request.url = request.url?.appending(queryItems: query)
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw TransportError.unreachable
        }
        if HomeServer.outOfReach(response) { throw TransportError.unreachable }
        switch Self.status(response) {
        case 200: return data
        case 401: throw TransportError.signedOut
        case let status: throw TransportError.refused(status)
        }
    }

    // MARK: The live stream

    public func liveChanges() -> AsyncThrowingStream<Int, Error>? {
        // The stream tells of the main conversation only: a side chat would load again at each change there (SIDE-1b).
        guard sideChatId == nil else { return nil }
        let (stream, continuation) = AsyncThrowingStream<Int, Error>.makeStream()
        let task = Task {
            do {
                for try await line in try await openChanges().lines {
                    if let number = Self.changedNumber(in: line) { continuation.yield(number) }
                }
                continuation.finish()
            } catch is URLError {
                continuation.finish()
            } catch {
                continuation.finish(throwing: error)
            }
        }
        continuation.onTermination = { _ in task.cancel() }
        return stream
    }

    /// The stream, open. A connection that fails before it opens is out of reach; one that breaks once open, or is let
    /// go of, only ends: the app connects again when it wants to.
    private func openChanges() async throws -> URLSession.AsyncBytes {
        // The backend sends a keep-alive every 15 seconds, so the quiet limit of a request holds here too.
        let (bytes, response): (URLSession.AsyncBytes, URLResponse)
        do {
            (bytes, response) = try await session.bytes(for: request("conversation/changes"))
        } catch let error as URLError where error.code != .cancelled {
            throw TransportError.unreachable
        }
        // The tunnel's error page: out of reach, opened again after a wait (MAR-205).
        if HomeServer.outOfReach(response) { throw TransportError.unreachable }
        switch Self.status(response) {
        case 200: return bytes
        case 401: throw TransportError.signedOut
        case let status: throw TransportError.refused(status)
        }
    }

    /// The number in a `data:` line of the change stream; nil for any other line.
    static func changedNumber(in line: String) -> Int? {
        guard line.hasPrefix("data:") else { return nil }
        struct Changed: Decodable { var number: Int }
        return try? JSONDecoder().decode(Changed.self, from: Data(line.dropFirst(5).utf8)).number
    }

    // MARK: A turn

    public func send(_ text: String, attachments: [Attachment], id: String, earlier: [String])
        -> AsyncThrowingStream<TurnUpdate, Error> {
        stream { yield in
            if !earlier.isEmpty, let waiting = try await lookUp(earlier, yield) {
                try await answerThePhonesQuestions(in: waiting.reply, yield)
            } else {
                let content = MemberContent.sent(text, attachments)
                let reply = try await post([["id": id, "role": "user", "content": content]], runId: id, after: Reply(), yield)
                try await answerThePhonesQuestions(in: reply, yield)
            }
        }
    }

    public func answer(_ question: String, yes: Bool) -> AsyncThrowingStream<TurnUpdate, Error> {
        stream { yield in
            // AG-UI's resume, as the backend's model library reads it. No message: the question's id stands for it.
            let resume: [String: Any] = ["interruptId": question, "status": "resolved", "payload": ["approved": yes]]
            let reply = try await post([], runId: UUID().uuidString, after: Reply(), yield, resume: [resume])
            try await answerThePhonesQuestions(in: reply, yield)
        }
    }

    /// Gives the message by one of these ids when it waits for the phone's answer, and nil when the backend has none by
    /// them. Throws when it has one that does not wait, or is still answering one that may be it. Tries as often as for
    /// a broken turn. Asked first, because the backend takes a message it holds for one to answer again, and cuts
    /// everything said after it from the conversation.
    private func lookUp(_ ids: [String], _ yield: Yield) async throws -> WaitingForThePhone? {
        for delay in [nil] + retryDelays.map(Optional.some) {
            if let delay {
                yield(.reconnecting)
                try await Task.sleep(for: delay)
            }
            guard let soFar = try await reachable({ try await conversation(newest: Self.searchedMessages) }) else {
                continue
            }
            let waiting = phone == nil ? nil : soFar.waiting.flatMap { ids.contains($0.asked) ? $0 : nil }
            if waiting == nil, soFar.messages.contains(where: { ids.contains($0.id) }) {
                throw TransportError.alreadyArrived
            }
            if soFar.running { throw TransportError.busy }
            return waiting
        }
        throw TransportError.unreachable
    }

    /// What `ask` gives, or nil when the backend is out of reach.
    private func reachable<T>(_ ask: () async throws -> T) async throws -> T? {
        do { return try await ask() } catch TransportError.unreachable { return nil }
    }

    public func follow() -> AsyncThrowingStream<TurnUpdate, Error> {
        stream { yield in
            // Only a turn that broke is asked for again: one that ended, or none, is done here (MAR-112).
            guard try await catchUp(runId: nil, yield).0 == .broken else { return }
            try await reconnect(runId: nil, yield)
        }
    }

    public func seen(_ runId: String) async {
        // The backend announces nothing on the phone for a side chat, so there is nothing to tell it.
        guard sideChatId == nil, var request = try? request("agent/seen", method: "POST") else { return }
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["runId": runId])
        _ = try? await session.data(for: request)
    }

    public func stopTurn() async {
        guard let request = try? request("agent/stop", method: "POST") else { return }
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

    /// While the turn that ended with `ended` left Marcel waiting for the phone: asks the phone, and posts its answers
    /// as the next turn, which carries the reply on.
    private func answerThePhonesQuestions(in ended: Reply, _ yield: Yield) async throws {
        guard let phone else { return }
        var reply = ended
        var rounds = 0
        while !reply.questionsForThePhone.isEmpty {
            // Held back while the phone was to answer; past the last round, the turn is left as it ended.
            guard rounds < Self.mostRoundsWithThePhone else { return yield(.reply(reply)) }
            rounds += 1
            yield(.askingThePhone)
            var messages: [[String: Any]] = []
            for question in reply.questionsForThePhone {
                let answer = await phone.answer(question)
                messages.append(["id": UUID().uuidString, "role": "tool", "toolCallId": question.id,
                                 "content": answer.json])
            }
            // Nobody listens any more: the phone may be another member's by now, and so its token (MAR-117).
            try Task.checkCancellation()
            reply.carryingOn()
            reply = try await post(messages, runId: UUID().uuidString, after: reply, yield)
        }
    }

    /// Posts one turn and follows it to its end, going on from `earlier`. Gives the reply as it ended. `resume`: the
    /// member's answers to questions, which the turn carries out.
    private func post(_ messages: [[String: Any]], runId: String, after earlier: Reply, _ yield: Yield,
                      resume: [[String: Any]] = []) async throws -> Reply {
        var request = try request(agentPath, method: "POST")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        var body: [String: Any] = [
            "threadId": Self.thread,
            "runId": runId,
            "messages": messages,
            "tools": [Any](),
            "context": [Any](),
        ]
        if !resume.isEmpty { body["resume"] = resume }
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        do {
            let (bytes, response) = try await session.bytes(for: request)
            // The tunnel's error page: out of reach, and the message may still have arrived. Found out below.
            switch HomeServer.outOfReach(response) ? nil : Self.status(response) {
            case nil: break
            case 200:
                let (heard, reply) = try await read(bytes, runId: runId, from: earlier, yield)
                if heard == .ended { return reply }
            case 401: throw TransportError.signedOut
            case 409: throw TransportError.busy
            case 413, 415, 422: throw await Self.notTaken(bytes, status: Self.status(response))
            case let status?: throw TransportError.refused(status)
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
            let (bytes, response) = try await session.bytes(for: request(agentPath))
            if HomeServer.outOfReach(response) { return (.broken, Reply()) }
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

    /// The backend's own sentence for a message it did not take (`{"detail": "…"}`), or the plain status without one.
    private static func notTaken(_ bytes: URLSession.AsyncBytes, status: Int) async -> TransportError {
        var data = Data()
        do {
            for try await byte in bytes where data.count < 4096 { data.append(byte) }
        } catch {
            return .refused(status)
        }
        let detail = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
        return detail.map(TransportError.notTaken) ?? .refused(status)
    }

    // MARK: A photo or file

    public func attachment(at address: String) async throws -> Data {
        // Only an address in the member's own inbox, as the backend gives it: never another place, nor another server.
        guard address.hasPrefix("/files/inbox/"), !address.contains(".."), !address.contains("?") else {
            throw TransportError.refused(404)
        }
        let request = try request(String(address.dropFirst()))
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw TransportError.unreachable
        }
        switch Self.status(response) {
        case 200: return data
        case 401: throw TransportError.signedOut
        case let status: throw TransportError.refused(status)
        }
    }

    // MARK: Requests

    /// Where the conversation (or the side chat) is read from.
    private var conversationPath: String { sideChatId.map { "side-chats/\($0)" } ?? "conversation" }
    /// Where a turn is posted, and the latest one read again.
    private var agentPath: String { sideChatId.map { "side-chats/\($0)/agent" } ?? "agent" }

    private func request(_ path: String, method: String = "GET") throws -> URLRequest {
        let token: String?
        do { token = try tokens.appToken() } catch { throw TransportError.tokenUnreadable }
        guard let token else { throw TransportError.signedOut }
        var request = URLRequest(url: address.appending(path: path), timeoutInterval: Self.quietLimit)
        request.sayLanguage()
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
