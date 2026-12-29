import Foundation

/// A message, mail, call or route Marcel fills in and the phone opens for the member (MAR-231). It is only ever opened:
/// iOS's own Messages, Mail, call question and Maps show it, and the member sends or starts it, or does not. Marcel never
/// sends anything.
public struct HandOff: Equatable, Sendable {
    public enum Kind: String, Sendable, CaseIterable {
        case message, mail, call, route
    }

    /// What Marcel asked in a way the phone cannot open; the sentence says what is wrong.
    public struct Wrong: Error, Equatable {
        public let sentence: String
    }

    public let kind: Kind
    /// Whom it goes to, or where the route goes, as it is opened.
    public let to: String
    /// What the phone opens: `sms:`, `mailto:`, `tel:` or a route on maps.apple.com.
    public let url: URL

    /// Reads `arguments`, the tool's JSON, and builds what the phone opens.
    public init(arguments: String) throws(Wrong) {
        guard let given = try? JSONSerialization.jsonObject(with: Data(arguments.utf8)) as? [String: Any],
              let kind = (given["kind"] as? String).flatMap(Kind.init(rawValue:))
        // not shown: words for the model
        else { throw Wrong(sentence: "kind is message, mail, call or route.") }
        let to = ((given["to"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let text = (given["text"] as? String) ?? ""
        self.kind = kind
        switch kind {
        case .message:
            let address = try Self.messageAddress(to)
            self.to = address
            url = URL(string: "sms:" + Self.encoded(address, keepingPlus: true) + Self.query([("body", text)], first: "&"))!
        case .mail:
            guard to.contains("@"), !to.contains(where: \.isWhitespace) else {
                // not shown: words for the model
                throw Wrong(sentence: "to is the mail address for a mail, as anna@example.com.")
            }
            self.to = to
            let subject = (given["subject"] as? String) ?? ""
            url = URL(string: "mailto:" + Self.encoded(to) + Self.query([("subject", subject), ("body", text)]))!
        case .call:
            self.to = try Self.number(to, for: "a call") // not shown: words for the model
            url = URL(string: "tel:" + Self.encoded(self.to, keepingPlus: true))!
        case .route:
            // not shown: words for the model
            guard !to.isEmpty else { throw Wrong(sentence: "to is the place or address the route goes to.") }
            self.to = to
            let travel = ["walking": "w", "transit": "r"][(given["travel"] as? String) ?? ""] ?? "d"
            url = URL(string: "https://maps.apple.com/" + Self.query([("daddr", to), ("dirflg", travel)]))!
        }
    }

    /// The app the member finds it in.
    public var app: String {
        switch kind {
        case .message: "Messages" // not shown: words for the model
        case .mail: "Mail" // not shown: words for the model
        case .call: "Phone" // not shown: words for the model
        case .route: "Maps" // not shown: words for the model
        }
    }

    var json: [String: Any] {
        let what = switch kind {
        case .message, .mail: "The member sends it, or not" // not shown: words for the model
        case .call: "iOS asks the member whether to call; the member decides" // not shown: words for the model
        case .route: "The member starts the route, or not" // not shown: words for the model
        }
        return ["opened": kind.rawValue, "to": to, "app": app, "sent": false,
                // not shown: words for the model
                "note": "\(app) is open with it filled in. \(what); Marcel is not told."]
    }

    /// A phone number, or an Apple ID's mail address, which Messages also sends to.
    private static func messageAddress(_ to: String) throws(Wrong) -> String {
        if to.contains("@"), !to.contains(where: \.isWhitespace) { return to }
        // not shown: words for the model
        return try number(to, for: "a message")
    }

    /// The digits of a phone number, with a + in front when it had one: "+32 470 12 34 56" is "+32470123456".
    private static func number(_ to: String, for what: String) throws(Wrong) -> String {
        let digits = to.filter(\.isASCII).filter(\.isNumber)
        guard digits.count >= 3, to.allSatisfy({ $0.isNumber || " +-./()".contains($0) }) else {
            // not shown: words for the model
            throw Wrong(sentence: "to is a phone number for \(what), as +32 470 12 34 56.")
        }
        return (to.hasPrefix("+") ? "+" : "") + digits
    }

    /// `?a=1&b=2` of the parts that are not empty; nothing when all are. `first` is what starts it.
    private static func query(_ parts: [(String, String)], first: String = "?") -> String {
        let given = parts.filter { !$0.1.isEmpty }.map { "\($0.0)=\(encoded($0.1))" }
        return given.isEmpty ? "" : first + given.joined(separator: "&")
    }

    /// Everything but letters, digits and `-._~` percent-encoded, so no word of Marcel's can add to the link: a `&` in
    /// a message is a `&` in the message, never a new part.
    /// The + of a phone number is kept: `sms:+32…` and `tel:+32…`.
    static func encoded(_ text: String, keepingPlus: Bool = false) -> String {
        var kept = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~")
        if keepingPlus { kept.insert("+") }
        return text.addingPercentEncoding(withAllowedCharacters: kept) ?? ""
    }
}
