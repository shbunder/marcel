import Foundation

/// One message in the member's conversation with Marcel.
public struct ChatMessage: Identifiable, Codable, Equatable, Sendable {
    public enum Author: String, Codable, Equatable, Sendable {
        /// The person holding the phone.
        case member
        case marcel
    }

    public let id: String
    public var author: Author
    public var text: String
    /// True while more of the text is still on its way.
    public var isArriving: Bool
    /// When it was said, if known.
    public var time: Date?
    /// The tools Marcel used for this reply. Nil for the member's messages and for replies without a tool.
    public var work: Work?
    /// The jobs this reply added or cancelled, in the backend's own words, never Marcel's (JOB-3).
    public var jobLines: [String]
    /// What Marcel asked the member's yes for in this reply, each a card under its words (MAR-10).
    public var approvals: [Approval]
    /// The member stopped this reply while it was being written: it is only what was written by then (MAR-259).
    public var stopped: Bool
    /// The connections Marcel offered in this reply, each a card under its words (MAR-8).
    public var offers: [ConnectionOffer]
    /// The cards Marcel showed in this reply, each under its words (MAR-227).
    public var cards: [A2UICard]
    /// The photos and files the member sent with it (MAR-242). Empty for Marcel's messages.
    public var attachments: [Attachment]
    /// The side chat this row was sent from, when it is an answer from a side chat (ADR-017). Nil for every other row.
    public var fromSideChat: SideChatReference?
    /// The notes Marcel wrote in this reply, each a "remembered" mark under its words (MAR-240).
    public var remembered: [Remembered]

    public init(id: String = UUID().uuidString, author: Author, text: String, isArriving: Bool = false,
                time: Date? = nil, work: Work? = nil, jobLines: [String] = [], approvals: [Approval] = [],
                stopped: Bool = false, offers: [ConnectionOffer] = [], cards: [A2UICard] = [],
                attachments: [Attachment] = [], fromSideChat: SideChatReference? = nil,
                remembered: [Remembered] = []) {
        self.id = id
        self.author = author
        self.text = text
        self.isArriving = isArriving
        self.time = time
        self.work = work
        self.jobLines = jobLines
        self.approvals = approvals
        self.stopped = stopped
        self.offers = offers
        self.cards = cards
        self.attachments = attachments
        self.fromSideChat = fromSideChat
        self.remembered = remembered
    }

    private enum CodingKeys: String, CodingKey {
        case id, author, text, isArriving, time, work, jobLines, approvals, stopped, offers, cards, attachments, fromSideChat
        case remembered
    }

    /// A message from the phone's copy. One kept by a version before cards has no approvals; one kept before replies
    /// could be stopped has no `stopped`: none of its replies was. One kept before offers has none (MAR-8). One kept
    /// before photos and files could be sent has no `attachments` (MAR-242), and one kept before cards none (MAR-227).
    /// One kept before the "remembered" marks has none (MAR-240).
    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(String.self, forKey: .id)
        author = try values.decode(Author.self, forKey: .author)
        text = try values.decode(String.self, forKey: .text)
        isArriving = try values.decode(Bool.self, forKey: .isArriving)
        time = try values.decodeIfPresent(Date.self, forKey: .time)
        work = try values.decodeIfPresent(Work.self, forKey: .work)
        jobLines = try values.decode([String].self, forKey: .jobLines)
        approvals = try values.decodeIfPresent([Approval].self, forKey: .approvals) ?? []
        stopped = try values.decodeIfPresent(Bool.self, forKey: .stopped) ?? false
        // An offer kept with an empty id or name, as an older version could read from the history, is not one.
        offers = (try? values.decodeIfPresent([ConnectionOffer].self, forKey: .offers)) ?? []
        cards = try values.decodeIfPresent([A2UICard].self, forKey: .cards) ?? []
        attachments = try values.decodeIfPresent([Attachment].self, forKey: .attachments) ?? []
        fromSideChat = try values.decodeIfPresent(SideChatReference.self, forKey: .fromSideChat)
        remembered = try values.decodeIfPresent([Remembered].self, forKey: .remembered) ?? []
    }

    /// The small grey line under a reply the member stopped.
    public static var stoppedLine: String { String(localized: "You stopped this reply.", bundle: .module) }
}

/// A note Marcel wrote in a reply (MAR-240): the "remembered" mark under its words, which opens the note. Written by the
/// backend, never by Marcel.
public struct Remembered: Codable, Equatable, Sendable {
    /// The mark's own id, as the backend gives it.
    public var id: String
    /// The note's name in the member's memory, such as `people.md`.
    public var note: String
    /// The first line of what was written.
    public var text: String

    public init(id: String, note: String, text: String) {
        self.id = id
        self.note = note
        self.text = text
    }

    /// The backend's activity kind for it.
    static let activity = "memory_saved"

    /// From an activity's content, `{"note", "text"}`. Nil when it has no note.
    init?(id: String, json: [String: Any]) {
        guard let note = json["note"] as? String, !note.isEmpty else { return nil }
        self.init(id: id, note: note, text: json["text"] as? String ?? "")
    }
}

/// The side chat an answer was sent from. The title is the one it had when it was sent; nil when it had none.
public struct SideChatReference: Codable, Equatable, Sendable {
    public var id: String
    public var title: String?

    public init(id: String, title: String?) {
        self.id = id
        self.title = title
    }
}

/// What Marcel did for one reply besides writing: the tools it used, and how long the reply took.
public struct Work: Codable, Equatable, Sendable {
    /// The tools' names, in the order they were used.
    public var steps: [String]
    public var started: Date?
    /// Nil while Marcel is still working.
    public var finished: Date?

    public init(steps: [String], started: Date? = nil, finished: Date? = nil) {
        self.steps = steps
        self.started = started
        self.finished = finished
    }

    /// The small grey line at the foot of the reply: "Worked 6 s · 2 steps", or "Working · 5 s · 2 steps" while it
    /// lasts. Nil when no tool was used: the line shows only then.
    public func line(now: Date) -> String? {
        guard !steps.isEmpty else { return nil }
        let count = String(localized: "\(steps.count) steps", bundle: .module)
        let took = started.map { Self.duration(from: $0, to: finished ?? now) }
        switch (finished, took) {
        case (nil, let took?): return String(localized: "Working · \(took) · \(count)", bundle: .module)
        case (nil, nil): return String(localized: "Working · \(count)", bundle: .module)
        case (_, let took?): return String(localized: "Worked \(took) · \(count)", bundle: .module)
        case (_, nil): return String(localized: "Worked · \(count)", bundle: .module)
        }
    }

    /// "6 s", "1 min 20 s", "2 min". Never negative, whatever the clocks say.
    static func duration(from start: Date, to end: Date) -> String {
        let seconds = max(0, Int(end.timeIntervalSince(start).rounded(.down)))
        guard seconds >= 60 else { return String(localized: "\(seconds) s", bundle: .module) }
        let rest = seconds % 60
        return rest == 0
            ? String(localized: "\(seconds / 60) min", bundle: .module)
            : String(localized: "\(seconds / 60) min \(rest) s", bundle: .module)
    }
}
