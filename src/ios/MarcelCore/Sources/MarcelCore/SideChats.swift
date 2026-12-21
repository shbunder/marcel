import Foundation

/// A side chat of the member, as the list shows it: a short conversation on the side, kept until it is deleted (ADR-017).
public struct SideChat: Equatable, Identifiable, Sendable {
    public let id: String
    /// The first words of its first message. Nil until one is sent.
    public var title: String?

    public init(id: String, title: String?) {
        self.id = id
        self.title = title
    }
}

/// The side chats list and starting one. The app knows only this; behind it is marcel-agent, or a stand-in.
public protocol SideChatsClient: Sendable {
    /// The member's side chats, the one changed last first.
    func list() async throws -> [SideChat]
    /// A new, empty side chat.
    func start() async throws -> SideChat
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
        return SideChat(id: id, title: object["title"] as? String)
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
        let chat = SideChat(id: "demo-side-\(made)", title: nil)
        chats.insert(chat, at: 0)
        return chat
    }
}
