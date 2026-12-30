import Foundation

/// The conversation so far, as `GET /conversation` gives it, turned into what the screen shows: one row per message
/// of the member, and one row per reply of Marcel, however many messages the backend stored for that reply (its
/// words, its tool calls, the tools' results). Messages the screen does not show (system, reasoning) are left out.
/// The conversation so far, and whether Marcel is still writing a reply that is not in it yet.
public struct Conversation: Equatable, Sendable {
    public var messages: [ChatMessage]
    public var running: Bool
    /// The member's assistant as it is now. Nil from an older backend that does not say.
    public var assistant: Assistant?
    /// The message Marcel cannot answer before the phone has answered it. Nil when there is none.
    public var waiting: WaitingForThePhone?
    /// Where the messages older than these begin, to ask for them with `ChatTransport.earlier`. Nil when these are the
    /// very first messages (MAR-107).
    public var older: String?
    /// The newest change these messages hold (MAR-161). Nil for an older page.
    public var latest: ConversationMark?

    public init(messages: [ChatMessage], running: Bool, assistant: Assistant? = nil,
                waiting: WaitingForThePhone? = nil, older: String? = nil, latest: ConversationMark? = nil) {
        self.messages = messages
        self.running = running
        self.assistant = assistant
        self.waiting = waiting
        self.older = older
        self.latest = latest
    }
}

/// The number of a change to the conversation at the backend, and the entry that number put in or took out. The two
/// together tell whether a phone's copy is still the backend's, also after a restore from a backup (ADR-026).
public struct ConversationMark: Codable, Equatable, Sendable {
    public var number: Int
    /// Nil before anything was said.
    public var entry: String?

    public init(number: Int, entry: String?) {
        self.number = number
        self.entry = entry
    }
}

/// What came into the conversation and what left it after a `ConversationMark`.
public struct ConversationChanges: Equatable, Sendable {
    public struct Change: Equatable, Sendable {
        public var isAdded: Bool
        public var entry: String
        /// The ids of the messages the entry holds.
        public var messages: [String]

        public init(isAdded: Bool, entry: String, messages: [String]) {
            self.isAdded = isAdded
            self.entry = entry
            self.messages = messages
        }
    }

    /// False when the mark is not one of the backend's: the phone's copy is of another conversation, or of one put
    /// back from a backup since.
    public var fits: Bool
    public var changes: [Change]

    public init(fits: Bool, changes: [Change] = []) {
        self.fits = fits
        self.changes = changes
    }
}

/// The newest message of a conversation, when Marcel asked the phone something for it and the answer did not arrive
/// (MAR-113). While `running`, the answer may be what Marcel is working on.
public struct WaitingForThePhone: Equatable, Sendable {
    /// The id of the member's message.
    public var asked: String
    /// The id of the row with what Marcel said and did for it so far.
    public var row: String
    /// The same as a reply, with Marcel's questions for the phone.
    public var reply: Reply

    public init(asked: String, row: String, reply: Reply) {
        self.asked = asked
        self.row = row
        self.reply = reply
    }

    /// Nil when nothing in these stored messages waits for the phone.
    fileprivate init?(_ stored: [SoFar.Message]) {
        // A reply the member stopped asks nothing any more (MAR-259).
        guard let at = stored.lastIndex(where: { $0.role == "user" }), !stored[at...].contains(where: \.stopped)
        else { return nil }
        var reply = Reply()
        for message in stored[at...] {
            if message.role == "assistant" {
                reply.apply(.text(messageId: message.id, delta: message.content ?? ""))
                for call in message.toolCalls ?? [] {
                    reply.apply(.toolStarted(id: call.id, name: call.function.name))
                    reply.apply(.toolArguments(id: call.id, delta: call.function.arguments ?? ""))
                }
            } else if message.role == "tool", let call = message.toolCallId {
                reply.apply(.toolResult(id: call))
            } else if message.activityType == "job_change", let line = message.note?.text {
                reply.apply(.jobLine(text: line))
            }
        }
        reply.apply(.runFinished(interrupts: []))
        guard !reply.questionsForThePhone.isEmpty,
              let row = stored[at...].first(where: { $0.role == "assistant" })?.id else { return nil }
        self.init(asked: stored[at].id, row: row, reply: reply)
    }
}

public enum ConversationHistory {
    public static func conversation(from data: Data) throws -> Conversation {
        struct Running: Decodable { var running: Bool? }
        let running = try JSONDecoder().decode(Running.self, from: data).running ?? false
        let assistant = Assistant.read(from: data)
        return Conversation(messages: try messages(from: data, assistant: (assistant ?? .marcel).name),
                            running: running, assistant: assistant,
                            waiting: WaitingForThePhone(try JSONDecoder().decode(SoFar.self, from: data).messages),
                            older: try JSONDecoder().decode(Older.self, from: data).older,
                            latest: try JSONDecoder().decode(Latest.self, from: data).latest)
    }

    /// `"latest"` of the newest page.
    private struct Latest: Decodable { var latest: ConversationMark? }

    /// The answer to "what came after this number": an added change holds its messages, a removed one only their ids.
    public static func changes(from data: Data) throws -> ConversationChanges {
        struct Answer: Decodable {
            struct Change: Decodable {
                struct Message: Decodable { var id: String }
                var op: String
                var entry: String
                var ids: [String]

                enum CodingKeys: CodingKey { case op, entry, messages }

                init(from decoder: any Decoder) throws {
                    let values = try decoder.container(keyedBy: CodingKeys.self)
                    op = try values.decode(String.self, forKey: .op)
                    entry = try values.decode(String.self, forKey: .entry)
                    ids = op == "add" ? try values.decode([Message].self, forKey: .messages).map(\.id)
                        : try values.decode([String].self, forKey: .messages)
                }
            }
            var fits: Bool
            var changes: [Change]
        }
        let answer = try JSONDecoder().decode(Answer.self, from: data)
        return ConversationChanges(fits: answer.fits, changes: answer.changes.map {
            .init(isAdded: $0.op == "add", entry: $0.entry, messages: $0.ids)
        })
    }

    /// An older page: its messages and where the next older one begins. Nothing waits in it: the newest page shows that.
    public static func earlier(from data: Data, assistant: String = Assistant.marcel.name) throws -> Conversation {
        Conversation(messages: try messages(from: data, assistant: assistant), running: false,
                     older: try JSONDecoder().decode(Older.self, from: data).older)
    }

    /// `"older"` of `GET /conversation`: where the older messages begin, or null.
    private struct Older: Decodable { var older: String? }

    /// The rows, each of Marcel's with the cards of what it asked in it (MAR-10). `assistant` is kept for the callers.
    public static func messages(from data: Data, assistant: String = Assistant.marcel.name) throws -> [ChatMessage] {
        let soFar = try JSONDecoder().decode(SoFar.self, from: data)
        let cards = questions(from: data)
        var rows: [ChatMessage] = []
        var reply: ReplySoFar?
        var asked: Date?
        func endReply() {
            if let done = reply?.row() { rows.append(done) }
            reply = nil
        }
        for message in soFar.messages {
            let time = soFar.times[message.id].flatMap(Self.date)
            switch message.role {
            case "user":
                endReply()
                rows.append(ChatMessage(id: message.id, author: .member, text: message.content ?? "", time: time,
                                        attachments: message.attachments))
                asked = time
            case "assistant":
                // What Marcel says after a question it asked stands under the card, as a reply of its own.
                if reply?.approvals.isEmpty == false { endReply() }
                if reply == nil { reply = ReplySoFar(id: message.id, time: time, asked: asked) }
                reply?.add(message, at: time, cards: cards)
            case "tool":
                reply?.answered(message.toolCallId, at: time)
            case "activity" where message.activityType == "job_change":
                // A job this reply added or cancelled, in the backend's words (JOB-3).
                if let line = message.note?.text { reply?.jobLines.append(line) }
            case "activity" where message.activityType == "side_chat_note":
                // An answer the member sent from a side chat to this conversation (ADR-017, ADR-025).
                guard let note = message.sideChat else { continue }
                endReply()
                rows.append(ChatMessage(id: message.id, author: .marcel, text: note.text, time: time,
                                        fromSideChat: SideChatReference(id: note.id, title: note.title)))
            case "activity" where message.activityType == ConnectionOffer.activity:
                // A connection Marcel offered in this reply, as the backend wrote it (MAR-8).
                if let offer = message.offer { reply?.offers.append(offer) }
            case "activity" where message.activityType == A2UICard.activity:
                // A card Marcel showed in this reply, as the backend checked it (MAR-227).
                if let card = message.card { reply?.cards.append(card) }
            case "activity" where message.activityType == Remembered.activity:
                // A note Marcel wrote in this reply, as the backend marked it (MAR-240).
                if let mark = message.remembered { reply?.remembered.append(mark) }
            case "activity" where message.activityType == "job_note" || message.activityType == "task_note":
                // Added by the backend while nobody watched: what a job the member asked for did (JOB-1), or, for the
                // owner only, that a connection's background task keeps failing or works again (KIT-13b).
                guard let text = message.note?.text else { continue }
                endReply()
                rows.append(ChatMessage(id: message.id, author: .marcel, text: text, time: time))
            default:
                continue
            }
        }
        endReply()
        return rows
    }

    /// The cards of the questions in a page, by their id. A card that cannot be read is left out.
    static func questions(from data: Data) -> [String: Approval] {
        guard let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let questions = object["questions"] as? [[String: Any]] else { return [:] }
        let cards = questions.compactMap { Approval(json: $0) }
        return Dictionary(cards.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    }

    /// The backend's times: ISO 8601, with or without fractions of a second.
    static func date(_ text: String) -> Date? {
        (try? Date(text, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true)))
            ?? (try? Date(text, strategy: Date.ISO8601FormatStyle()))
    }
}

/// One reply of Marcel while its messages are read.
private struct ReplySoFar {
    let id: String
    let time: Date?
    let asked: Date?
    var paragraphs: [String] = []
    var steps: [String] = []
    var jobLines: [String] = []
    /// The connections Marcel offered in this reply (MAR-8).
    var offers: [ConnectionOffer] = []
    /// The cards Marcel showed in this reply (MAR-227).
    var cards: [A2UICard] = []
    /// The notes Marcel wrote in this reply (MAR-240).
    var remembered: [Remembered] = []
    /// What Marcel asked the member's yes for in this reply (MAR-10).
    var approvals: [Approval] = []
    /// The member stopped this reply (MAR-259).
    var stopped = false
    /// The tool calls nobody answered yet, by call id, with the tool's name.
    var waiting: [String: String] = [:]
    var last: Date?

    init(id: String, time: Date?, asked: Date?) {
        self.id = id
        self.time = time
        self.asked = asked
    }

    mutating func add(_ message: SoFar.Message, at time: Date?, cards: [String: Approval]) {
        if let text = message.content, !text.isEmpty { paragraphs.append(text) }
        stopped = stopped || message.stopped
        for call in message.toolCalls ?? [] {
            steps.append(call.function.name)
            waiting[call.id] = call.function.name
            // The backend's question id for a call: the model library's.
            if let card = cards["int-" + call.id] { approvals.append(card) }
        }
        last = time ?? last
    }

    mutating func answered(_ call: String?, at time: Date?) {
        if let call { waiting[call] = nil }
        last = time ?? last
    }

    func row() -> ChatMessage {
        // A phone tool nobody answered, that is not a question on a card, waits for the phone (MAR-120).
        var shown = paragraphs
        // A stopped reply waits for nothing: a tool it was calling was stopped with it (MAR-259).
        let asked = Set(approvals.map(\.id))
        if !stopped,
           waiting.contains(where: { PhoneAnswer.tools.contains($0.value) && !asked.contains("int-" + $0.key) }),
           approvals.allSatisfy({ !$0.isOpen }) {
            shown.append(Reply.waitingForThePhone)
        }
        let work = steps.isEmpty ? nil : Work(steps: steps, started: self.asked, finished: last)
        return ChatMessage(id: id, author: .marcel, text: shown.joined(separator: "\n\n"), time: time, work: work,
                           jobLines: jobLines, approvals: approvals, stopped: stopped, offers: offers,
                           cards: cards, remembered: remembered)
    }
}

/// `{"messages": [AG-UI messages], "times": {id: ISO time}}`.
private struct SoFar: Decodable {
    struct Message: Decodable {
        struct Call: Decodable {
            struct Function: Decodable {
                var name: String
                var arguments: String?
            }

            var id: String
            var function: Function
        }

        var id: String
        var role: String
        /// The words. Of a member's message with photos or files (MAR-242), its words parts joined.
        var content: String?
        /// The photos and files of a member's message, by their addresses (MAR-242).
        var attachments: [Attachment] = []
        var toolCalls: [Call]?
        var toolCallId: String?
        var activityType: String?
        /// An activity's content, such as what a job did.
        var note: Note?
        /// An activity's content when it is a connection Marcel offered (MAR-8).
        var offer: ConnectionOffer?
        /// An activity's content when it is a card Marcel showed (MAR-227).
        var card: A2UICard?
        /// An activity's content when it is the mark of a note Marcel wrote (MAR-240).
        var remembered: Remembered?
        /// Marcel's words in a reply the member stopped (MAR-259).
        var stopped: Bool

        /// A side chat's answer sent to the conversation: its side chat, title and text.
        var sideChat: SideChatNote?

        struct Note: Decodable { var text: String? }

        struct Mark: Decodable {
            var note: String
            var text: String?
        }

        struct SideChatNote: Decodable {
            var id: String
            var title: String?
            var text: String

            enum CodingKeys: String, CodingKey { case id = "side_chat_id", title, text }
        }

        /// One part of a member's message: words, or a photo or file (MAR-242).
        struct Part: Decodable {
            struct Source: Decodable {
                var type: String
                var value: String
                var mimeType: String?
            }

            var type: String
            var text: String?
            var source: Source?

            func attachment(id: String) -> Attachment? {
                guard type == "image" || type == "document", let source else { return nil }
                let mediaType = source.mimeType ?? (type == "image" ? "image/jpeg" : "application/pdf")
                switch source.type {
                case "url": return Attachment(id: id, mediaType: mediaType, address: source.value)
                case "data": return Attachment(id: id, mediaType: mediaType, data: Data(base64Encoded: source.value))
                default: return nil
                }
            }
        }

        enum CodingKeys: CodingKey { case id, role, content, toolCalls, toolCallId, activityType, stopped }

        init(from decoder: any Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            id = try values.decode(String.self, forKey: .id)
            role = try values.decode(String.self, forKey: .role)
            content = try? values.decodeIfPresent(String.self, forKey: .content)
            toolCalls = try values.decodeIfPresent([Call].self, forKey: .toolCalls)
            toolCallId = try values.decodeIfPresent(String.self, forKey: .toolCallId)
            activityType = try values.decodeIfPresent(String.self, forKey: .activityType)
            note = try? values.decodeIfPresent(Note.self, forKey: .content)
            sideChat = try? values.decodeIfPresent(SideChatNote.self, forKey: .content)
            offer = try? values.decodeIfPresent(ConnectionOffer.self, forKey: .content)
            card = (try? values.decodeIfPresent(A2UICard.Wire.self, forKey: .content)).flatMap(A2UICard.init(wire:))
            stopped = try values.decodeIfPresent(Bool.self, forKey: .stopped) ?? false
            if activityType == Remembered.activity, let mark = try? values.decodeIfPresent(Mark.self, forKey: .content),
               !mark.note.isEmpty {
                remembered = Remembered(id: id, note: mark.note, text: mark.text ?? "")
            }
            if content == nil, let parts = try? values.decodeIfPresent([Part].self, forKey: .content) {
                let messageId = id
                content = parts.compactMap(\.text).joined(separator: " ")
                attachments = parts.enumerated().compactMap { at, part in part.attachment(id: "\(messageId).\(at)") }
            }
        }
    }

    var messages: [Message]
    var times: [String: String]
}
