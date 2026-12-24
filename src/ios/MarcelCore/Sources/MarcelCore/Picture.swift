import Foundation

/// A picture Marcel made and showed in the conversation (MAR-229): a file in the member's own `outputs/` at the home
/// server, fetched as a PNG from `address` with the phone's app token.
public struct Picture: Codable, Equatable, Hashable, Sendable {
    /// Its name in `outputs/`, such as `chart.svg`.
    public var name: String
    /// Where the backend serves it as a PNG, such as `/files/outputs/chart.svg?as=png`.
    public var address: String

    /// The only addresses a picture is fetched from: the member's own pictures. Anything else in a line is not shown,
    /// so no line can have the phone ask the server for something else with its token.
    public static let addressStart = "/files/outputs/"

    /// Nil when the address is not one of the member's own pictures.
    public init?(name: String, address: String) {
        guard address.hasPrefix(Self.addressStart), !address.contains("..") else { return nil }
        self.name = name
        self.address = address
    }

    /// From the content of a `picture` activity: `{"name": …, "address": …}`.
    init?(content: [String: Any]?) {
        guard let name = content?["name"] as? String, let address = content?["address"] as? String else { return nil }
        self.init(name: name, address: address)
    }
}

extension ChatTransport {
    /// A transport that is not the backend has no pictures.
    public func picture(at address: String) async throws -> Data { throw TransportError.refused(404) }
}
