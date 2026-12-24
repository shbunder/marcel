import Foundation

/// One event of a reply, as marcel-agent sends it: AG-UI, one JSON object per `data:` line of a server-sent event
/// stream. Only the events the app uses are named; every other kind is kept as `.other` and changes nothing.
public enum AGUIEvent: Equatable, Sendable {
    /// The turn starts. `asked` is the member's message it answers, as the backend repeats it (MAR-103); nil for a turn
    /// that carries the phone's answer, and from an older backend.
    case runStarted(runId: String, asked: ChatMessage? = nil)
    case textStarted(messageId: String)
    case text(messageId: String, delta: String)
    case textEnded(messageId: String)
    case toolStarted(id: String, name: String)
    /// A piece of what a tool is asked: the pieces, joined, are its arguments as JSON.
    case toolArguments(id: String, delta: String)
    case toolEnded(id: String)
    case toolResult(id: String)
    /// A job was added or cancelled: the line the backend wrote for it, never Marcel's words (JOB-3).
    case jobLine(text: String)
    /// Marcel showed a picture it made (MAR-229).
    case picture(Picture)
    /// The turn is over. `interrupts` holds what Marcel asks the member's say-so for; empty when it simply finished.
    case runFinished(interrupts: [String])
    /// The turn failed or ran over its time. `message` is the backend's plain sentence for the member; `code` says
    /// which kind (`took_too_long`, `daily_limit`, `failed`), nil from a backend that sends none.
    case runError(message: String, code: String?)
    case other(type: String)

    /// Reads one line of the stream. Nil for anything that is not a `data:` line holding an event: blank lines,
    /// comments, other fields, and data that is not JSON.
    public init?(line: some StringProtocol) {
        guard line.hasPrefix("data:") else { return nil }
        // The space after `data:` is optional; the JSON reader skips it.
        let payload = line.dropFirst("data:".count)
        guard let object = try? JSONSerialization.jsonObject(with: Data(payload.utf8)) as? [String: Any],
              let type = object["type"] as? String
        else { return nil }
        self = Self.event(type, object)
    }

    private static func event(_ type: String, _ object: [String: Any]) -> AGUIEvent {
        func text(_ key: String) -> String { object[key] as? String ?? "" }
        switch type {
        case "RUN_STARTED": return .runStarted(runId: text("runId"), asked: asked(object["input"] as? [String: Any]))
        case "TEXT_MESSAGE_START": return .textStarted(messageId: text("messageId"))
        case "TEXT_MESSAGE_CONTENT": return .text(messageId: text("messageId"), delta: text("delta"))
        case "TEXT_MESSAGE_END": return .textEnded(messageId: text("messageId"))
        case "TOOL_CALL_START": return .toolStarted(id: text("toolCallId"), name: text("toolCallName"))
        case "TOOL_CALL_ARGS": return .toolArguments(id: text("toolCallId"), delta: text("delta"))
        case "TOOL_CALL_END": return .toolEnded(id: text("toolCallId"))
        case "TOOL_CALL_RESULT": return .toolResult(id: text("toolCallId"))
        case "RUN_FINISHED":
            let outcome = object["outcome"] as? [String: Any]
            let interrupts = outcome?["interrupts"] as? [[String: Any]] ?? []
            return .runFinished(interrupts: interrupts.map { $0["message"] as? String ?? "" })
        case "RUN_ERROR": return .runError(message: text("message"), code: object["code"] as? String)
        case "ACTIVITY_SNAPSHOT" where text("activityType") == "job_change":
            guard let line = (object["content"] as? [String: Any])?["text"] as? String else { return .other(type: type) }
            return .jobLine(text: line)
        case "ACTIVITY_SNAPSHOT" where text("activityType") == "picture":
            guard let picture = Picture(content: object["content"] as? [String: Any]) else { return .other(type: type) }
            return .picture(picture)
        default: return .other(type: type)
        }
    }

    /// What the member asked, from what the turn was started with: its last message, when that is the member's.
    private static func asked(_ input: [String: Any]?) -> ChatMessage? {
        guard let last = (input?["messages"] as? [[String: Any]])?.last, last["role"] as? String == "user",
              let id = last["id"] as? String else { return nil }
        return ChatMessage(id: id, author: .member, text: last["content"] as? String ?? "")
    }
}

/// Marcel's reply as far as it has arrived: its text, the tools it used, and how the turn ended. Built by applying
/// the turn's events in order, from its first; nothing here touches the network.
public struct Reply: Equatable, Sendable {
    public enum Outcome: Equatable, Sendable {
        case finished
        /// Marcel wants to do something that needs the member's say-so. Approvals are a later story.
        case needsApproval
        /// The backend's sentence for what went wrong, and its code.
        case failed(message: String, code: String?)
    }

    public struct Step: Equatable, Sendable {
        public var id: String
        public var name: String
        public var done: Bool
        /// What the tool was asked, as JSON; empty when it was asked nothing.
        public var arguments = ""
    }

    /// Shown in place of an approval until approvals are built, with the assistant's own name.
    public static func approvalsComeLater(assistant name: String) -> String {
        "\(name) wants to do something; approvals come later."
    }

    /// Shown under a stored reply that stopped while it waited for the phone's answer and never got it (MAR-120).
    public static let waitingForThePhone = "Marcel was waiting for an answer from your phone."

    /// The same, for an assistant called Marcel.
    public static let approvalsComeLater = approvalsComeLater(assistant: Assistant.marcel.name)

    /// The turn this is, from its first event.
    public private(set) var runId: String?
    /// The member's message this turn answers, when its first event says so.
    public private(set) var asked: ChatMessage?
    public private(set) var text = ""
    public private(set) var steps: [Step] = []
    /// The jobs this reply added or cancelled, in the backend's words (JOB-3).
    public private(set) var jobLines: [String] = []
    /// The pictures Marcel showed in this reply (MAR-229).
    public private(set) var pictures: [Picture] = []
    /// Nil until the turn is over.
    public private(set) var outcome: Outcome?
    /// The text message the last words belong to: a reply can be several, around its tool steps.
    private var speaking: String?

    public init() {}

    /// The reply after one more event. Events after the turn is over change nothing.
    public mutating func apply(_ event: AGUIEvent) {
        guard outcome == nil else { return }
        switch event {
        case .runStarted(let runId, let asked): (self.runId, self.asked) = (runId, asked)
        case .text(let message, let delta) where !delta.isEmpty:
            // A new text message after a tool step starts a new paragraph.
            if let speaking, speaking != message { text += "\n\n" }
            text += delta
            speaking = message
        case .toolStarted(let id, let name): steps.append(Step(id: id, name: name, done: false))
        case .toolArguments(let id, let delta):
            if let at = steps.firstIndex(where: { $0.id == id }) { steps[at].arguments += delta }
        case .toolResult(let id): if let at = steps.firstIndex(where: { $0.id == id }) { steps[at].done = true }
        case .jobLine(let line): jobLines.append(line)
        case .picture(let picture): pictures.append(picture)
        case .runFinished(let interrupts): outcome = interrupts.isEmpty ? .finished : .needsApproval
        case .runError(let message, let code): outcome = .failed(message: message, code: code)
        default: break
        }
    }

    /// The reply a whole recorded stream adds up to.
    public static func reading(_ lines: some Sequence<some StringProtocol>) -> Reply {
        var reply = Reply()
        for line in lines {
            if let event = AGUIEvent(line: line) { reply.apply(event) }
        }
        return reply
    }

    /// What the member reads, with the assistant's own name in the sentence that stands in for an approval.
    public func shownText(assistant name: String) -> String {
        guard outcome == .needsApproval else { return text }
        let sentence = Self.approvalsComeLater(assistant: name)
        return text.isEmpty ? sentence : text + "\n\n" + sentence
    }

    /// What the member reads: the text, and for an approval the sentence that stands in for it (for Marcel).
    public var shownText: String { shownText(assistant: Assistant.marcel.name) }

    /// What Marcel asked the phone, once the turn has ended waiting for the phone's answer (LOC-1).
    public var questionsForThePhone: [Step] {
        guard outcome == .finished else { return [] }
        return steps.filter { !$0.done && PhoneAnswer.tools.contains($0.name) }
    }

    /// The same reply, going on in the turn that carries the phone's answers: its questions count as answered.
    mutating func carryingOn() {
        let asked = Set(questionsForThePhone.map(\.id))
        for at in steps.indices where asked.contains(steps[at].id) { steps[at].done = true }
        outcome = nil
        runId = nil
    }

    /// True while a tool is running: Marcel is working, not writing.
    public var isUsingATool: Bool { steps.contains { !$0.done } && outcome == nil }

    /// True once there is something to show for it.
    public var hasContent: Bool { !shownText.isEmpty || !steps.isEmpty }
}
