import Foundation

/// One message in the member's conversation with Marcel.
public struct ChatMessage: Identifiable, Equatable, Sendable {
    public enum Author: Equatable, Sendable {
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

    public init(id: String = UUID().uuidString, author: Author, text: String, isArriving: Bool = false,
                time: Date? = nil, work: Work? = nil, jobLines: [String] = []) {
        self.id = id
        self.author = author
        self.text = text
        self.isArriving = isArriving
        self.time = time
        self.work = work
        self.jobLines = jobLines
    }
}

/// What Marcel did for one reply besides writing: the tools it used, and how long the reply took.
public struct Work: Equatable, Sendable {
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
