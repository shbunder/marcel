import Foundation

/// What Marcel asks the member's yes for, as the card in the conversation shows it (MAR-10). marcel-agent hands it with
/// the question (the interrupt's `metadata.card`) and in the conversation (`questions`).
///
/// The sentence is the connection's own words, with each value the AI chose kept apart from them (`Part.value`), so the
/// card draws a value as a value and a cleverly worded one cannot pass for the question (KIT-2b). The details hold
/// every value whole, such as the mail's text, for the member to read before saying yes.
public struct Approval: Codable, Equatable, Sendable, Identifiable {
    public enum Part: Codable, Equatable, Sendable {
        /// The connection's own words, or marcel-agent's for a question of its own.
        case words(String)
        /// A value the AI chose, on one line, cut short.
        case value(String)
    }

    /// One value of what Marcel wants to do, by the name the connection gives it.
    public struct Detail: Codable, Equatable, Sendable {
        public var name: String
        /// The whole value. Line breaks stay; characters nobody sees, and those that turn the text around, do not.
        public var value: String

        public init(name: String, value: String) {
            self.name = name
            self.value = value
        }

        /// The name as the card shows it: "first_day" as "First day".
        public var label: String {
            let spaced = name.replacingOccurrences(of: "_", with: " ").trimmingCharacters(in: .whitespaces)
            return spaced.prefix(1).uppercased() + spaced.dropFirst()
        }
    }

    public enum Answer: String, Codable, Equatable, Sendable {
        /// The member said yes, and it was done.
        case yes
        /// The member said no, by the button or by typing something else.
        case no
        /// The member said yes, and it is not known whether it was done. It is not done again (MAR-200).
        case notKnown = "not_known"
    }

    /// The question's id: what the member's yes or no answers.
    public var id: String
    public var sentence: [Part]
    /// The connection's words for the yes button, such as "Send". Nil: "Yes".
    public var button: String?
    public var details: [Detail]
    /// Nil while the question is open.
    public var answer: Answer?

    public init(id: String, sentence: [Part], button: String? = nil, details: [Detail] = [], answer: Answer? = nil) {
        self.id = id
        self.sentence = sentence
        self.button = button
        self.details = details
        self.answer = answer
    }

    /// The question in plain text, with each value between quotes: for VoiceOver, and where a card cannot be drawn.
    public var plainSentence: String {
        sentence.map { part in
            switch part {
            case .words(let words): words
            case .value(let value): "“\(value)”"
            }
        }.joined()
    }

    /// Whether the member can still say yes or no.
    public var isOpen: Bool { answer == nil }
}

extension Approval {
    /// The card from marcel-agent's JSON: `{"id", "says": [{"words"} | {"value"}], "button", "details": [{"name",
    /// "value"}], "answer"}`. Nil when it is not one: without an id or a sentence. Values are cleaned here once more,
    /// whatever the backend did, so the card never shows a line break or a turned-around text inside the sentence.
    public init?(json object: [String: Any], id fallback: String? = nil) {
        guard let id = (object["id"] as? String) ?? fallback, !id.isEmpty,
              let says = object["says"] as? [[String: Any]] else { return nil }
        let sentence: [Part] = says.compactMap { part in
            if let words = part["words"] as? String { return .words(words) }
            if let value = part["value"] as? String { return .value(Self.oneLine(value)) }
            return nil
        }
        guard !sentence.isEmpty else { return nil }
        let details = (object["details"] as? [[String: Any]] ?? []).compactMap { detail -> Detail? in
            guard let name = detail["name"] as? String, let value = detail["value"] as? String else { return nil }
            return Detail(name: Self.oneLine(name), value: Self.cleaned(value))
        }
        let button = (object["button"] as? String).map(Self.oneLine).flatMap { $0.isEmpty ? nil : $0 }
        let answer = (object["answer"] as? String).flatMap(Answer.init(rawValue:))
        self.init(id: id, sentence: sentence, button: button, details: details, answer: answer)
    }

    /// Characters of one value the sentence shows, the … of a longer one included; as marcel-agent's LONGEST_VALUE.
    static let longestInTheSentence = 200
    /// Characters of one detail the card shows, the … of a longer one included.
    static let longestDetail = 4000

    /// A value as the sentence shows it: one plain line, cut short, with no double quotes of its own.
    public static func oneLine(_ text: String) -> String {
        let line = cleaned(text).split(whereSeparator: \.isWhitespace).joined(separator: " ")
        let unquoted = String(line.map { quotes.contains($0) ? "'" : $0 })
        return cut(unquoted, at: longestInTheSentence)
    }

    /// A value as a detail shows it: its lines kept, characters nobody sees taken out, cut short.
    public static func cleaned(_ text: String) -> String {
        var kept = String.UnicodeScalarView()
        for scalar in text.replacingOccurrences(of: "\r\n", with: "\n").unicodeScalars {
            if scalar == "\n" { kept.append(scalar); continue }
            switch scalar.properties.generalCategory {
            case .control, .format, .privateUse, .surrogate, .unassigned, .lineSeparator, .paragraphSeparator:
                // \r\n and the line separators read as a line break; everything else nobody sees reads as a space.
                if scalar == "\r" || scalar.properties.generalCategory == .lineSeparator
                    || scalar.properties.generalCategory == .paragraphSeparator {
                    kept.append("\n")
                } else {
                    kept.append(" ")
                }
            default: kept.append(scalar)
            }
        }
        return cut(String(kept).trimmingCharacters(in: .whitespacesAndNewlines), at: longestDetail)
    }

    private static func cut(_ text: String, at most: Int) -> String {
        guard text.count > most else { return text }
        return String(text.prefix(most - 1)).trimmingCharacters(in: .whitespaces) + "…"
    }

    /// Every character that reads as a double quote: inside a value it could seem to end it.
    private static let quotes: Set<Character> = ["\"", "“", "”", "„", "‟", "«", "»", "″", "‶", "〝", "〞", "〟", "＂", "˝", "ˮ", "ʺ"]
}
