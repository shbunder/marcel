import Foundation

/// The link the backend prints for a new phone: `https://<backend address>/pair#<one-time code>`. It works once.
public struct PairingLink: Equatable, Sendable {
    /// Where the backend is, without the `/pair`.
    public let backend: URL
    /// The one-time code the backend trades for an app token.
    public let code: String

    /// The backend accepts no longer code.
    static let longestCode = 200
    /// Plain HTTP only reaches a backend on this machine (the simulator next to a backend on the laptop).
    static let thisMachine: Set<String> = ["127.0.0.1", "localhost", "::1"]

    /// Reads a scanned or pasted link. Throws `PairingLinkError.notSafe` for a pairing link with plain HTTP to another
    /// machine, and `.notAPairingLink` for anything else.
    public init(_ text: String) throws {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard var parts = URLComponents(string: text),
              let scheme = parts.scheme?.lowercased(), let host = parts.host, !host.isEmpty,
              scheme == "https" || scheme == "http",
              parts.user == nil, parts.password == nil, parts.query == nil,
              parts.path.hasSuffix("/pair"),
              let code = parts.fragment, !code.isEmpty, code.count <= Self.longestCode,
              !code.contains(where: \.isWhitespace), text.hasSuffix("#" + code)
        else { throw PairingLinkError.notAPairingLink }
        parts.fragment = nil
        parts.path = String(parts.path.dropLast("/pair".count))
        guard let backend = parts.url else { throw PairingLinkError.notAPairingLink }
        guard scheme == "https" || Self.thisMachine.contains(Self.bare(host)) else { throw PairingLinkError.notSafe }
        self.backend = backend
        self.code = code
    }

    /// An IPv6 host without its square brackets.
    private static func bare(_ host: String) -> String {
        host.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
    }
}

public enum PairingLinkError: Error, LocalizedError, Equatable {
    case notAPairingLink
    /// A pairing link in every other way, but plain HTTP to another machine.
    case notSafe

    public var errorDescription: String? {
        switch self {
        case .notAPairingLink:
            String(localized: """
                That is not a Marcel pairing link. A link looks like https://…/pair#… and comes from the person who \
                runs Marcel at home.
                """, bundle: .module)
        case .notSafe:
            String(localized: """
                This link starts with http://, which is not safe. Ask the person who runs Marcel at home for a link \
                that starts with https://.
                """, bundle: .module)
        }
    }
}
