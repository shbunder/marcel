import Foundation

/// What every client that talks to the home server reads the same way (MAR-205).
enum HomeServer {
    /// The statuses of the tunnel in front of marcel-agent's address, when it cannot reach marcel-agent: its error
    /// page for a home server that is down or slow (502, 503, 504), and Cloudflare's own (520 to 530).
    static let tunnelStatuses = Set([502, 503, 504] + Array(520...530))

    /// Whether this answer comes from the tunnel and not from marcel-agent: Marcel is then out of reach, as without a
    /// network, and nothing was refused. marcel-agent's own 503 is JSON and keeps its meaning.
    static func outOfReach(_ response: URLResponse) -> Bool {
        guard let http = response as? HTTPURLResponse, tunnelStatuses.contains(http.statusCode) else { return false }
        guard http.statusCode == 503 else { return true }
        let type = http.value(forHTTPHeaderField: "Content-Type") ?? ""
        return !type.lowercased().hasPrefix("application/json")
    }
}

/// The app token could not be read from the Keychain just now (it is locked, or busy). The phone stays paired and asks
/// again later; only the home server's refusal unpairs it.
public struct TokenUnreadable: Error, Equatable {
    public init() {}
}

extension TokenSource {
    /// The token, nil when there is none to send. A Keychain that cannot be read throws `TokenUnreadable`.
    func appToken() throws -> String? {
        do { return try token() } catch { throw TokenUnreadable() }
    }
}
