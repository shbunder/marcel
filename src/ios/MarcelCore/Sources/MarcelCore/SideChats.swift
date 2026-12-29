import Foundation

/// A side chat of the member, as the list shows it: a short conversation on the side, kept until it is deleted (ADR-017).
public struct SideChat: Hashable, Identifiable, Sendable {
    public let id: String
    /// The first words of its first message. Nil until one is sent.
    public var title: String?
    /// When it last changed, for the day on its line in the list. Nil when the backend did not say.
    public var updated: Date?

    public init(id: String, title: String?, updated: Date? = nil) {
        self.id = id
        self.title = title
        self.updated = updated
    }
}

/// The side chats list and starting one. The app knows only this; behind it is marcel-agent, or a stand-in.
public protocol SideChatsClient: Sendable {
    /// The member's side chats, the one changed last first.
    func list() async throws -> [SideChat]
    /// A new, empty side chat.
    func start() async throws -> SideChat
    /// Deletes a side chat for good. Its conversation goes with it.
    func delete(_ id: String) async throws
    /// Adds the text, as the member chose it, to the end of the main conversation, from the side chat it came from.
    func sendToConversation(_ text: String, from id: String) async throws
    /// The texts already sent to the main conversation from this side chat. Asked before a send is tried again, so an
    /// answer whose reply was lost is not sent twice.
    func sentToConversation(from id: String) async throws -> [String]
}

/// The real client: marcel-agent's `/side-chats` requests, with the phone's app token.
public struct BackendSideChats: SideChatsClient {
    public let address: URL
    private let tokens: any TokenSource
    private let session: URLSession

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral)) {
        self.address = address
        self.tokens = tokens
        self.session = session
    }

    public func list() async throws -> [SideChat] {
        let (data, status) = try await send(request("side-chats"))
        guard status == 200 else { throw Self.failure(status) }
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let chats = object["side_chats"] as? [[String: Any]] else { throw TransportError.refused(status) }
        return try chats.map(Self.chat(from:))
    }

    public func start() async throws -> SideChat {
        var request = try request("side-chats")
        request.httpMethod = "POST"
        let (data, status) = try await send(request)
        guard status == 201 else { throw Self.failure(status) }
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw TransportError.refused(status)
        }
        return try Self.chat(from: object)
    }

    public func delete(_ id: String) async throws {
        var request = try request("side-chats/\(id)")
        request.httpMethod = "DELETE"
        let (_, status) = try await send(request)
        guard status == 204 else { throw Self.failure(status) }
    }

    public func sendToConversation(_ text: String, from id: String) async throws {
        var request = try request("side-chats/\(id)/to-conversation")
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["text": text])
        let (_, status) = try await send(request)
        guard status == 201 else { throw Self.failure(status) }
    }

    public func sentToConversation(from id: String) async throws -> [String] {
        let (data, status) = try await send(request("conversation"))
        guard status == 200 else { throw Self.failure(status) }
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let messages = object["messages"] as? [[String: Any]] else { throw TransportError.refused(status) }
        return messages.compactMap { message -> String? in
            guard message["activityType"] as? String == "side_chat_note",
                  let content = message["content"] as? [String: Any],
                  content["side_chat_id"] as? String == id else { return nil }
            return content["text"] as? String
        }
    }

    private func request(_ path: String) throws -> URLRequest {
        guard let token = try? tokens.token() else { throw TransportError.signedOut }
        var request = URLRequest(url: address.appending(path: path), timeoutInterval: 30)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        return request
    }

    private func send(_ request: URLRequest) async throws -> (Data, Int) {
        do {
            let (data, response) = try await session.data(for: request)
            return (data, (response as? HTTPURLResponse)?.statusCode ?? 0)
        } catch let error as URLError where error.code != .cancelled {
            throw TransportError.unreachable
        }
    }

    private static func failure(_ status: Int) -> TransportError {
        status == 401 ? .signedOut : .refused(status)
    }

    private static func chat(from object: [String: Any]) throws -> SideChat {
        guard let id = object["id"] as? String else { throw TransportError.refused(0) }
        return SideChat(id: id, title: object["title"] as? String,
                        updated: (object["updated"] as? String).flatMap(ConversationHistory.date))
    }
}

/// The side chats of a stand-in, kept in memory: the demo, and previews. Nothing reaches a backend.
public actor MemorySideChats: SideChatsClient {
    private var chats: [SideChat]
    private var made = 0

    public init(_ chats: [SideChat] = []) {
        self.chats = chats
    }

    public func list() async throws -> [SideChat] { chats }

    public func start() async throws -> SideChat {
        made += 1
        let chat = SideChat(id: "demo-side-\(made)", title: nil, updated: .now)
        chats.insert(chat, at: 0)
        return chat
    }

    public func delete(_ id: String) async throws {
        chats.removeAll { $0.id == id }
    }

    public func sendToConversation(_ text: String, from id: String) async throws {}

    public func sentToConversation(from id: String) async throws -> [String] { [] }
}
