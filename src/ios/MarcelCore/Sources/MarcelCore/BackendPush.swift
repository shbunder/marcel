import Foundation

/// Tells marcel-agent where Apple reaches this phone (PUSH-1), so a reply that ends while the app is closed is
/// announced on the phone. The notification says only that the assistant answered, never what.
public struct BackendPush: Sendable {
    public let address: URL
    private let tokens: any TokenSource
    let session: URLSession

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral)) {
        self.address = address
        self.tokens = tokens
        self.session = session
    }

    public enum Refused: Error { case signedOut, outOfReach, status(Int) }

    /// `deviceToken` as iOS gives it; `sandbox` for an app built from Xcode, which Apple reaches at its test address.
    public func give(_ deviceToken: Data, sandbox: Bool) async throws {
        let token: String?
        do { token = try tokens.appToken() } catch { throw Refused.outOfReach }
        guard let token else { throw Refused.signedOut }
        var request = URLRequest(url: address.appending(path: "push"))
        request.sayLanguage()
        request.httpMethod = "PUT"
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let hex = deviceToken.map { String(format: "%02x", $0) }.joined()
        request.httpBody = try JSONSerialization.data(withJSONObject: ["address": hex, "sandbox": sandbox])
        let (_, response) = try await session.data(for: request)
        if HomeServer.outOfReach(response) { throw Refused.outOfReach }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else { throw Refused.status(status) }
    }
}
