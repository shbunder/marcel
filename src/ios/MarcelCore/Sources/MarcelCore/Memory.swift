import Foundation

/// What the member's Marcel remembers (MAR-240): their notes, one line each, in the groups of their index.
public struct MemoryGroup: Decodable, Equatable, Sendable {
    /// The heading of the index the notes stand under; nil for those under none, which come first.
    public var title: String?
    public var notes: [MemoryLine]

    public init(title: String?, notes: [MemoryLine]) {
        self.title = title
        self.notes = notes
    }
}

/// One note's line on the Memory page.
public struct MemoryLine: Decodable, Equatable, Hashable, Sendable {
    /// Its name in the member's memory, such as `people.md`.
    public var name: String
    /// What it is about: its first line.
    public var line: String

    public init(name: String, line: String) {
        self.name = name
        self.line = line
    }
}

/// One note whole, and where it was last written.
public struct MemoryNote: Decodable, Equatable, Sendable {
    /// Where in the conversation, or in a side chat, the note was last written.
    public struct Learned: Decodable, Equatable, Sendable {
        /// The id of its "remembered" mark there.
        public var messageId: String
        public var at: Date?

        public init(messageId: String, at: Date?) {
            self.messageId = messageId
            self.at = at
        }

        enum CodingKeys: String, CodingKey { case messageId = "message_id", at }

        public init(from decoder: any Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            messageId = try values.decode(String.self, forKey: .messageId)
            at = try values.decodeIfPresent(String.self, forKey: .at).flatMap(ConversationHistory.date)
        }
    }

    public var name: String
    public var line: String
    public var text: String
    /// Nil for a note written before the marks were kept.
    public var learned: Learned?
    /// The side chat it was last written in; nil for the conversation.
    public var sideChatId: String?

    public init(name: String, line: String, text: String, learned: Learned? = nil, sideChatId: String? = nil) {
        self.name = name
        self.line = line
        self.text = text
        self.learned = learned
        self.sideChatId = sideChatId
    }

    enum CodingKeys: String, CodingKey { case name, line, text, learned, sideChatId = "side_chat_id" }
}

/// The member's memory on the home server: list, read one, forget one. Only ever their own.
public protocol MemoryClient: Sendable {
    func groups() async throws -> [MemoryGroup]
    func note(_ name: String) async throws -> MemoryNote
    /// "Forget this": the note is deleted on the home server.
    func forget(_ name: String) async throws
}

/// Why the memory could not be read or a note not forgotten.
public enum MemoryError: Error, Equatable, Sendable {
    /// The backend no longer knows this phone's token. The app goes back to the welcome screen.
    case signedOut
    case outOfReach
    /// The note is not there (any more): forgotten, perhaps on another phone.
    case gone
    case unexpected(Int)

    /// What the member reads.
    public var sentence: String {
        switch self {
        case .signedOut: TransportError.signedOut.sentence(assistant: Assistant.marcel.name)
        case .outOfReach: ConnectionsError.outOfReach.sentence
        case .gone: String(localized: "This note is no longer in your memory.", bundle: .module)
        case .unexpected(let status): TransportError.refused(status).sentence(assistant: Assistant.marcel.name)
        }
    }
}

/// The real client: marcel-agent's `/memory` requests, with the phone's app token.
public struct BackendMemory: MemoryClient {
    public let address: URL
    private let tokens: any TokenSource
    let session: URLSession

    static let wait: TimeInterval = 15

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral)) {
        self.address = address
        self.tokens = tokens
        self.session = session
    }

    public func groups() async throws -> [MemoryGroup] {
        struct Page: Decodable { var groups: [MemoryGroup] }
        return try read(Page.self, from: try await send("GET", to: "memory")).groups
    }

    public func note(_ name: String) async throws -> MemoryNote {
        try read(MemoryNote.self, from: try await send("GET", to: "memory/\(name)"))
    }

    public func forget(_ name: String) async throws {
        let (_, status) = try await send("DELETE", to: "memory/\(name)")
        try check(status, ok: 204)
    }

    private func read<Value: Decodable>(_ kind: Value.Type, from answer: (Data, Int)) throws -> Value {
        try check(answer.1, ok: 200)
        guard let value = try? JSONDecoder().decode(kind, from: answer.0) else { throw MemoryError.unexpected(answer.1) }
        return value
    }

    private func check(_ status: Int, ok: Int) throws {
        switch status {
        case ok: return
        case 401: throw MemoryError.signedOut
        case 404: throw MemoryError.gone
        default: throw MemoryError.unexpected(status)
        }
    }

    private func send(_ method: String, to path: String) async throws -> (Data, Int) {
        let token: String?
        // A Keychain that cannot be read just now: as out of reach, tried again later (MAR-205).
        do { token = try tokens.appToken() } catch { throw MemoryError.outOfReach }
        guard let token else { throw MemoryError.signedOut }
        var request = URLRequest(url: address.appending(path: path), timeoutInterval: Self.wait)
        request.sayLanguage()
        request.httpMethod = method
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw MemoryError.outOfReach
        }
        if HomeServer.outOfReach(response) { throw MemoryError.outOfReach }
        return (data, (response as? HTTPURLResponse)?.statusCode ?? 0)
    }
}

/// A memory kept in the app itself, for previews, snapshots and tests: nothing goes over the network.
public actor MemoryInTheApp: MemoryClient {
    private var kept: [MemoryGroup]
    private var notes: [String: MemoryNote]
    /// What `groups()` and `note(_:)` fail with instead, while set.
    public var failure: MemoryError?
    /// The names forgotten, in order.
    public private(set) var forgotten: [String] = []

    public init(groups: [MemoryGroup] = [], notes: [MemoryNote] = []) {
        kept = groups
        self.notes = Dictionary(notes.map { ($0.name, $0) }, uniquingKeysWith: { first, _ in first })
    }

    public func fail(with error: MemoryError?) { failure = error }

    public func groups() async throws -> [MemoryGroup] {
        if let failure { throw failure }
        return kept
    }

    public func note(_ name: String) async throws -> MemoryNote {
        if let failure { throw failure }
        guard let note = notes[name] else { throw MemoryError.gone }
        return note
    }

    public func forget(_ name: String) async throws {
        if let failure { throw failure }
        guard notes.removeValue(forKey: name) != nil else { throw MemoryError.gone }
        forgotten.append(name)
        kept = kept.compactMap { group in
            let left = group.notes.filter { $0.name != name }
            return left.isEmpty ? nil : MemoryGroup(title: group.title, notes: left)
        }
    }
}
