import Foundation

/// What the member changes about their assistant. What is nil stays as it was.
public struct AssistantChange: Encodable, Equatable, Sendable {
    public var name: String?
    public var tone: String?
    /// An avatar's short code.
    public var avatar: String?

    public init(name: String? = nil, tone: String? = nil, avatar: String? = nil) {
        self.name = name
        self.tone = tone
        self.avatar = avatar
    }
}

/// Changes the member's own assistant.
public protocol AssistantClient: Sendable {
    /// Answers the assistant as it now is.
    func change(_ change: AssistantChange) async throws -> Assistant
}

/// Why a change to the assistant did not go through. Nothing was changed.
public enum AssistantError: Error, Equatable, Sendable {
    /// The backend no longer knows this phone's token. The app goes back to the welcome screen.
    case signedOut
    case outOfReach
    /// The backend does not allow this value (422), with its reason.
    case refused(String)
    case unexpected(Int)

    /// What the member reads.
    public var sentence: String {
        switch self {
        case .signedOut: TransportError.signedOut.sentence(assistant: Assistant.marcel.name)
        case .outOfReach: ConnectionsError.outOfReach.sentence
        // The backend's reason is half a sentence: "an assistant needs a name".
        case .refused(let reason): reason.prefix(1).uppercased() + reason.dropFirst() + "."
        case .unexpected(let status): TransportError.refused(status).sentence(assistant: Assistant.marcel.name)
        }
    }
}

/// The real client: marcel-agent's `PATCH /assistant`, with the phone's app token.
public struct BackendAssistant: AssistantClient {
    public let address: URL
    private let tokens: any TokenSource
    private let session: URLSession

    static let wait: TimeInterval = 15

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral)) {
        self.address = address
        self.tokens = tokens
        self.session = session
    }

    public func change(_ change: AssistantChange) async throws -> Assistant {
        guard let token = try? tokens.token() else { throw AssistantError.signedOut }
        var request = URLRequest(url: address.appending(path: "assistant"), timeoutInterval: Self.wait)
        request.sayLanguage()
        request.httpMethod = "PATCH"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(change)
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw AssistantError.outOfReach
        }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        switch status {
        case 200:
            guard let now = try? JSONDecoder().decode(Assistant.self, from: data) else {
                throw AssistantError.unexpected(status)
            }
            return now
        case 401: throw AssistantError.signedOut
        case 422:
            struct Refusal: Decodable { var detail: String }
            guard let refusal = try? JSONDecoder().decode(Refusal.self, from: data) else {
                throw AssistantError.unexpected(status)
            }
            throw AssistantError.refused(refusal.detail)
        default: throw AssistantError.unexpected(status)
        }
    }
}
