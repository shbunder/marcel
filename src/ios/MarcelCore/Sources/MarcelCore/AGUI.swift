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
    /// Marcel offers one of the member's connections, as the backend wrote it (MAR-8).
    case connectionOffer(ConnectionOffer)
    /// Marcel shows a card, described in A2UI, as the backend checked it (MAR-227).
    case card(A2UICard)
    /// Marcel wrote a note in the member's memory: the "remembered" mark the backend wrote for it (MAR-240).
    case remembered(Remembered)
    /// The turn is over. `interrupts` holds what Marcel asks the member's yes for, each as its card (MAR-10); empty
    /// when it simply finished.
    case runFinished(interrupts: [Approval])
    /// The turn is over because the member stopped it (MAR-259): AG-UI's `cancelled` outcome.
    case runStopped
    /// The turn failed or ran over its time. `message` is the backend's plain sentence for the member; `code` says
    /// which kind (`took_too_long`, `daily_limit`, `failed`), nil from a backend that sends none. `tryAgainAt`: at the
    /// daily limit, when the family's new day begins (MAR-205); nil from a backend that does not say.
    case runError(message: String, code: String?, tryAgainAt: Date? = nil)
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
            if outcome?["type"] as? String == "cancelled" { return .runStopped }
            let interrupts = outcome?["interrupts"] as? [[String: Any]] ?? []
            return .runFinished(interrupts: interrupts.compactMap(Self.approval))
        case "RUN_ERROR":
            let at = (object["tryAgainAt"] as? String).flatMap { try? Date($0, strategy: .iso8601) }
            return .runError(message: text("message"), code: object["code"] as? String, tryAgainAt: at)
        case "ACTIVITY_SNAPSHOT" where text("activityType") == "job_change":
            guard let line = (object["content"] as? [String: Any])?["text"] as? String else { return .other(type: type) }
            return .jobLine(text: line)
        case "ACTIVITY_SNAPSHOT" where text("activityType") == ConnectionOffer.activity:
            guard let content = object["content"] as? [String: Any], let offer = ConnectionOffer(json: content)
            else { return .other(type: type) }
            return .connectionOffer(offer)
        case "ACTIVITY_SNAPSHOT" where text("activityType") == Remembered.activity:
            guard let content = object["content"] as? [String: Any],
                  let mark = Remembered(id: text("messageId"), json: content)
            else { return .other(type: type) }
            return .remembered(mark)
        case "ACTIVITY_SNAPSHOT" where text("activityType") == A2UICard.activity:
            guard let content = object["content"] as? [String: Any],
                  let data = try? JSONSerialization.data(withJSONObject: content),
                  let card = A2UICard(content: data)
            else { return .other(type: type) }
            return .card(card)
        default: return .other(type: type)
        }
    }

    /// One question of the turn's end, as its card. From a backend that sends no card, the question's own sentence.
    private static func approval(_ interrupt: [String: Any]) -> Approval? {
        guard let id = interrupt["id"] as? String, !id.isEmpty else { return nil }
        if let card = (interrupt["metadata"] as? [String: Any])?["card"] as? [String: Any],
           let approval = Approval(json: card, id: id) {
            return approval
        }
        let message = interrupt["message"] as? String ?? ""
        return Approval(id: id, sentence: [.words(message.isEmpty ? String(localized: "Marcel wants to do something.", bundle: .module) : message)])
    }

    /// What the member asked, from what the turn was started with: its last message, when that is the member's.
    private static func asked(_ input: [String: Any]?) -> ChatMessage? {
        guard let last = (input?["messages"] as? [[String: Any]])?.last, last["role"] as? String == "user",
              let id = last["id"] as? String else { return nil }
        let content = MemberContent(last["content"], messageId: id)
        return ChatMessage(id: id, author: .member, text: content.text, attachments: content.attachments)
    }
}

/// Marcel's reply as far as it has arrived: its text, the tools it used, and how the turn ended. Built by applying
/// the turn's events in order, from its first; nothing here touches the network.
public struct Reply: Equatable, Sendable {
    public enum Outcome: Equatable, Sendable {
        case finished
        /// Marcel wants to do something that needs the member's yes: `Reply.approvals` says what (MAR-10).
        case needsApproval
        /// The backend's sentence for what went wrong, and its code.
        case failed(message: String, code: String?)
        /// The member stopped it (MAR-259). What was written by then is kept in the conversation.
        case stopped
    }

    public struct Step: Equatable, Sendable {
        public var id: String
        public var name: String
        public var done: Bool
        /// What the tool was asked, as JSON; empty when it was asked nothing.
        public var arguments = ""
    }

    /// Shown under a stored reply that stopped while it waited for the phone's answer and never got it (MAR-120).
    public static var waitingForThePhone: String {
        String(localized: "Marcel was waiting for an answer from your phone.", bundle: .module)
    }

    /// The turn this is, from its first event.
    public private(set) var runId: String?
    /// The member's message this turn answers, when its first event says so.
    public private(set) var asked: ChatMessage?
    public private(set) var text = ""
    public private(set) var steps: [Step] = []
    /// The jobs this reply added or cancelled, in the backend's words (JOB-3).
    public private(set) var jobLines: [String] = []
    /// The connections Marcel offered in this reply, each a card (MAR-8).
    public private(set) var offers: [ConnectionOffer] = []
    /// The cards Marcel showed in this reply (MAR-227).
    public private(set) var cards: [A2UICard] = []
    /// The notes Marcel wrote in this reply (MAR-240).
    public private(set) var remembered: [Remembered] = []
    /// What Marcel asks the member's yes for, once the turn ended asking (MAR-10).
    public private(set) var approvals: [Approval] = []
    /// Nil until the turn is over.
    public private(set) var outcome: Outcome?
    /// When it failed at the daily limit: when sending again can help, as the backend says (MAR-205).
    public private(set) var tryAgainAt: Date?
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
        case .connectionOffer(let offer): offers.append(offer)
        case .card(let card): cards.append(card)
        case .remembered(let mark): remembered.append(mark)
        case .runFinished(let interrupts):
            approvals = interrupts
            outcome = interrupts.isEmpty ? .finished : .needsApproval
        case .runStopped: outcome = .stopped
        case .runError(let message, let code, let at): (outcome, tryAgainAt) = (.failed(message: message, code: code), at)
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

    /// What the member reads. What Marcel asks the member's yes for is not in it: it stands on its card (MAR-10).
    public var shownText: String { text }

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
    public var hasContent: Bool { !shownText.isEmpty || !steps.isEmpty || !approvals.isEmpty || !offers.isEmpty
        || !cards.isEmpty }
}
