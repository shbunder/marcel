import Foundation

/// Tells the home server that this phone disconnects (MAR-261), so its app token is let in no longer and its push
/// address hears nothing more. The phone forgets itself first; this gets the token it had.
public protocol DisconnectTelling: Sendable {
    /// True when the server took it, or no longer knew the token. False when it could not be reached or refused.
    func disconnect(token: String) async -> Bool
}

/// The real one: `DELETE <backend>/phone` with the phone's app token.
public struct BackendDisconnect: DisconnectTelling {
    /// Seconds to wait for a server out of reach before saying it was not told.
    public static let patience: TimeInterval = 10

    public let address: URL
    let session: URLSession

    public init(address: URL, session: URLSession = BackendDisconnect.session()) {
        self.address = address
        self.session = session
    }

    public static func session() -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = patience
        configuration.timeoutIntervalForResource = patience
        return URLSession(configuration: configuration)
    }

    public func disconnect(token: String) async -> Bool {
        var request = URLRequest(url: address.appending(path: "phone"))
        request.sayLanguage()
        request.httpMethod = "DELETE"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        guard let (_, response) = try? await session.data(for: request) else { return false }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        // 401: the server no longer knows this token, which is what disconnecting asks of it.
        return (200..<300).contains(status) || status == 401
    }
}

extension Pairing {
    /// "Disconnect this phone": the phone forgets itself at once, as `forget` does, and gets back what tells the
    /// server it was paired with, with the token it had (MAR-261). A phone that was not paired has nothing to tell.
    public func leave(telling server: (PairedBackend) -> any DisconnectTelling) -> @Sendable () async -> Bool {
        guard let backend, let token = try? tokens(for: backend).token() else {
            forget()
            return { true }
        }
        let telling = server(backend)
        forget()
        return { await telling.disconnect(token: token) }
    }
}
