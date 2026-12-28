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
    /// The member stopped this reply while it was being written: it is only what was written by then (MAR-259).
    public var stopped: Bool
    /// The photos and files the member sent with it (MAR-242). Empty for Marcel's messages.
    public var attachments: [Attachment]

    public init(id: String = UUID().uuidString, author: Author, text: String, isArriving: Bool = false,
                time: Date? = nil, work: Work? = nil, jobLines: [String] = [], stopped: Bool = false,
                attachments: [Attachment] = []) {
        self.id = id
        self.author = author
        self.text = text
        self.isArriving = isArriving
        self.time = time
        self.work = work
        self.jobLines = jobLines
        self.stopped = stopped
        self.attachments = attachments
    }

    /// A copy kept on the phone before replies could be stopped has no `stopped`: none of its replies was. One kept before
    /// photos and files could be sent has no `attachments`.
    public init(from decoder: any Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(String.self, forKey: .id)
        author = try values.decode(Author.self, forKey: .author)
        text = try values.decode(String.self, forKey: .text)
        isArriving = try values.decode(Bool.self, forKey: .isArriving)
        time = try values.decodeIfPresent(Date.self, forKey: .time)
        work = try values.decodeIfPresent(Work.self, forKey: .work)
        jobLines = try values.decode([String].self, forKey: .jobLines)
        stopped = try values.decodeIfPresent(Bool.self, forKey: .stopped) ?? false
        attachments = try values.decodeIfPresent([Attachment].self, forKey: .attachments) ?? []
    }

    /// The small grey line under a reply the member stopped.
    public static let stoppedLine = "You stopped this reply."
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
        let count = steps.count == 1 ? "1 step" : "\(steps.count) steps"
        let took = started.map { Self.duration(from: $0, to: finished ?? now) }
        switch (finished, took) {
        case (nil, let took?): return "Working · \(took) · \(count)"
        case (nil, nil): return "Working · \(count)"
        case (_, let took?): return "Worked \(took) · \(count)"
        case (_, nil): return "Worked · \(count)"
        }
    }

    /// "6 s", "1 min 20 s", "2 min". Never negative, whatever the clocks say.
    static func duration(from start: Date, to end: Date) -> String {
        let seconds = max(0, Int(end.timeIntervalSince(start).rounded(.down)))
        guard seconds >= 60 else { return "\(seconds) s" }
        let rest = seconds % 60
        return rest == 0 ? "\(seconds / 60) min" : "\(seconds / 60) min \(rest) s"
    }
}
