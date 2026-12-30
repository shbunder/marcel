import Foundation

/// One of the member's connections that Marcel offers in the conversation, as a card under its reply (MAR-8).
/// marcel-agent writes it, never the AI, and only for a connection the member can have: it comes with the offer tool's
/// result (an AG-UI activity `connection_offer`) and stays in the conversation the same way.
///
/// It holds the connection's id and name and nothing to fill in: the card's Connect button opens the app's own sign-in
/// for that connection, so the card itself never asks for a password. Whether the connection is on comes from the
/// member's connections (`GET /connections`), never from the offer, so a card shows it is on once it is.
public struct ConnectionOffer: Codable, Equatable, Hashable, Sendable, Identifiable {
    /// The connection's id, as the connection service gives it.
    public var connection: String
    /// Its name, as the service gave it when it was offered.
    public var name: String

    public var id: String { connection }

    public init(connection: String, name: String) {
        self.connection = connection
        self.name = name
    }

    private enum CodingKeys: CodingKey { case connection, name }

    /// From the history or the phone's copy. Either part missing or empty fails, as from the stream (`init?(json:)`).
    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        let connection = try values.decode(String.self, forKey: .connection)
        let name = try values.decode(String.self, forKey: .name)
        guard !connection.isEmpty, !name.isEmpty else {
            throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "empty"))
        }
        self.init(connection: connection, name: name)
    }

    /// From the activity's content. Nil when either part is missing or empty.
    init?(json: [String: Any]) {
        guard let connection = json["connection"] as? String, !connection.isEmpty,
              let name = json["name"] as? String, !name.isEmpty else { return nil }
        self.init(connection: connection, name: name)
    }

    /// The kind of AG-UI activity it comes as.
    static let activity = "connection_offer"
}
