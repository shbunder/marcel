import Foundation

/// What the phone answers when Marcel asks it something only the phone knows (LOC-1). marcel-agent declares these
/// tools; when Marcel calls one, the turn ends with the question, and the app sends the answer as the next turn's
/// message, so the member sees one reply.
public enum PhoneAnswer: Equatable, Sendable {
    /// The town, and the position to about a kilometre: never the street.
    case located(place: String, latitude: Double, longitude: Double, timeZone: String)
    /// The member's calendar and reminders for the days asked (PHONE-1).
    case calendar(CalendarPage)
    /// The people in the member's contacts whose name matches the one asked (MAR-231).
    case contacts(ContactsPage)
    /// A message, mail, call or route opened for the member to send or start, or not (MAR-231).
    case handedOff(HandOff)
    /// The phone has nothing that opens this hand-off, such as Mail when it is not installed.
    case couldNotOpen(HandOff)
    /// The member has not allowed Marcel to see this: "where this phone is", "their calendar and reminders",
    /// "their contacts".
    case notAllowed(to: String)
    /// Marcel asked in a way the phone cannot answer; the sentence says what is wrong.
    case wrongQuestion(String)
    /// No position came in time.
    case unknown

    /// The tools the phone answers, by the names marcel-agent gives them.
    public static let tools: Set<String> = ["phone_location", "phone_calendar", "phone_contacts", "phone_hand_off"]

    /// The answer as the model reads it: JSON with its keys in a fixed order.
    public var json: String {
        let object: [String: Any] = switch self {
        case let .located(place, latitude, longitude, timeZone):
            ["place": place, "latitude": Self.aboutAKilometre(latitude),
             "longitude": Self.aboutAKilometre(longitude), "time_zone": timeZone]
        case let .calendar(page): page.json
        case let .contacts(page): page.json
        case let .handedOff(handOff): handOff.json
        case let .couldNotOpen(handOff):
            // not shown: words for the model
            ["error": "This phone could not open \(handOff.app), so nothing was opened and nothing was sent.",
             "sent": false]
        // not shown: words for the model
        case let .notAllowed(what): ["error": "The member has not allowed Marcel to see \(what)."]
        case let .wrongQuestion(sentence): ["error": sentence]
        case .unknown: ["error": "This phone could not tell where it is just now."] // not shown: words for the model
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
    /// `question` is the tool Marcel called, with what it asked in `arguments`.
    func answer(_ question: Reply.Step) async -> PhoneAnswer
}
