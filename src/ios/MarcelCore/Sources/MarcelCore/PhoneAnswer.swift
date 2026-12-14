import Foundation

/// What the phone answers when Marcel asks it something only the phone knows (LOC-1). marcel-agent declares these
/// tools; when Marcel calls one, the turn ends with the question, and the app sends the answer as the next turn's
/// message, so the member sees one reply.
public enum PhoneAnswer: Equatable, Sendable {
    /// The town, and the position to about a kilometre: never the street.
    case located(place: String, latitude: Double, longitude: Double, timeZone: String)
    /// The member has not allowed it.
    case notAllowed
    /// No position came in time.
    case unknown

    /// The tools the phone answers, by the names marcel-agent gives them.
    public static let tools: Set<String> = ["phone_location"]

    /// The answer as the model reads it: JSON with its keys in a fixed order.
    public var json: String {
        let object: [String: Any] = switch self {
        case let .located(place, latitude, longitude, timeZone):
            ["place": place, "latitude": Self.aboutAKilometre(latitude),
             "longitude": Self.aboutAKilometre(longitude), "time_zone": timeZone]
        case .notAllowed: ["error": "The member has not allowed Marcel to see where this phone is."]
        case .unknown: ["error": "This phone could not tell where it is just now."]
        }
        let data = (try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys, .withoutEscapingSlashes])) ?? Data()
        return String(decoding: data, as: UTF8.self)
    }

    /// Two decimals of a degree: about a kilometre. A decimal number, so the JSON says 51.05, not 51.049999999999997.
    static func aboutAKilometre(_ degrees: Double) -> NSDecimalNumber {
        NSDecimalNumber(string: String(format: "%.2f", locale: Locale(identifier: "en_US_POSIX"), degrees))
    }
}

/// Answers Marcel's questions for the phone. The app's answers ask iOS; tests use a fake.
public protocol PhoneAnswering: Sendable {
    func answer(_ tool: String) async -> PhoneAnswer
}
