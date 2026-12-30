import Foundation

/// Tells marcel-agent where Apple reaches this phone's Live Activity (MAR-372), so Marcel in the Dynamic Island and on the
/// lock screen stays true while the app is closed: working, a question waiting, free again once it is answered.
public struct BackendIsland: Sendable {
    public let address: URL
    private let tokens: any TokenSource
    let session: URLSession

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral)) {
        self.address = address
        self.tokens = tokens
        self.session = session
    }

    public enum Refused: Error, Equatable { case signedOut, outOfReach, status(Int) }

    /// `update` changes the activity running now; `start` starts a new one after Apple's hours. Either may be left out:
    /// the server keeps what it had. `sandbox` for an app built from Xcode, which Apple reaches at its test address.
    public func give(update: Data? = nil, start: Data? = nil, sandbox: Bool) async throws {
        var body: [String: Any] = ["sandbox": sandbox]
        if let update { body["update"] = Self.hex(update) }
        if let start { body["start"] = Self.hex(start) }
        try await send("PUT", body: body)
    }

    /// The switch under "This phone" went off: the server tells this phone's island nothing more.
    public func forget() async throws {
        try await send("DELETE", body: nil)
    }

    static func hex(_ token: Data) -> String { token.map { String(format: "%02x", $0) }.joined() }

    private func send(_ method: String, body: [String: Any]?) async throws {
        let token: String?
        do { token = try tokens.appToken() } catch { throw Refused.outOfReach }
        guard let token else { throw Refused.signedOut }
        var request = URLRequest(url: address.appending(path: "island"))
        request.sayLanguage()
        request.httpMethod = method
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        let (_, response) = try await session.data(for: request)
        if HomeServer.outOfReach(response) { throw Refused.outOfReach }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else { throw Refused.status(status) }
    }
}
