import Foundation

/// What a turn tells the chat while it runs.
public enum TurnUpdate: Equatable, Sendable {
    /// Marcel's reply as far as it has arrived. Each update holds the whole reply so far, so after a reconnect the
    /// replayed turn simply replaces what was shown.
    case reply(Reply)
    /// The connection broke before the turn was over; the transport is trying to get it back.
    case reconnecting
    /// Marcel asked the phone something (LOC-1); the transport answers it and posts the answer as the next turn.
    case askingThePhone
}

/// How a message reaches Marcel and how the reply comes back. The chat knows only this; what is behind it (the
/// backend, or a stand-in) can change without the chat noticing.
public protocol ChatTransport: Sendable {
    /// The conversation so far, oldest first, and whether a reply is still being written.
    func conversation() async throws -> Conversation
    /// The page of messages before `cursor`, which the last `Conversation.older` gave: the older messages, scrolled to
    /// from the newest one back to the very first (MAR-107). A transport with no history has none.
    func earlier(before cursor: String) async throws -> Conversation
    /// Which of the messages by these ids the backend has, also further back than `conversation` gives. Not one that
    /// waits for the phone's answer.
    func has(_ ids: [String]) async throws -> Set<String>
    /// Sends the member's text as a new message with this id, which the backend keeps it under; the turn's run id is the
    /// same. `earlier` are the ids it was sent under before: when the backend has one of those it throws
    /// `alreadyArrived` and sends nothing, unless that one still waits for the phone's answer: then only that answer is
    /// sent, asked of the phone afresh (MAR-113). The stream ends when the turn is over (finished, waiting for an
    /// approval, or failed: see `Reply.outcome`), and throws a `TransportError` when it could not be followed to its end.
    /// `attachments`: the photos and files that go with it, with their bytes (MAR-242).
    func send(_ text: String, attachments: [Attachment], id: String, earlier: [String])
        -> AsyncThrowingStream<TurnUpdate, Error>
    /// The bytes of a photo or file the backend keeps, by the address the conversation gave it (MAR-242).
    func attachment(at address: String) async throws -> Data
    /// Sends the member's yes or no to the question by this id (MAR-10), and follows the turn that carries it out, or
    /// in which Marcel answers on a no. The backend carries out a yes once, however often it is sent: the same yes again
    /// gets the turn it started, which throws `notDelivered` here, and an answer to a question answered otherwise before
    /// throws `busy` or ends the turn as failed. The conversation, loaded after it, shows what was answered.
    func answer(_ question: String, yes: Bool) -> AsyncThrowingStream<TurnUpdate, Error>
    /// The latest turn again, from its first event, following it to its end if it is still running. Ends at once
    /// when there is none.
    func follow() -> AsyncThrowingStream<TurnUpdate, Error>
    /// The app has shown the end of the turn by this run id, so the backend does not announce it on the phone
    /// (PUSH-3). Never fails: a word that does not arrive only means the phone is told about a reply already seen.
    func seen(_ runId: String) async
    /// Stops the turn that is running, and returns once it is over (MAR-259): the stream of `send` then ends with the
    /// outcome `stopped`. Never fails: a stop that does not arrive leaves the reply to go on.
    func stopTurn() async
    /// The newest messages of the copy on this phone, to show before the backend answers (MAR-141). Nil without a copy.
    func held() -> Conversation?
    /// The phone is disconnected: the copy is gone when this returns, and nothing is kept any more.
    func forget()
    /// The backend's live stream of changes while the app is open (MAR-160, ADR-026 point 8): the number of the newest
    /// change to the member's conversation, once on connecting and again each time it moves. It carries no messages:
    /// the app loads the conversation for those. Ends when the connection ends; throws `signedOut` for a token taken
    /// back. Nil for a transport with no live stream.
    func liveChanges() -> AsyncThrowingStream<Int, Error>?
}

extension ChatTransport {
    /// Sends words alone.
    public func send(_ text: String, id: String, earlier: [String]) -> AsyncThrowingStream<TurnUpdate, Error> {
        send(text, attachments: [], id: id, earlier: earlier)
    }

    public func attachment(at address: String) async throws -> Data { throw TransportError.refused(404) }

    /// A transport without questions has nothing to answer.
    public func answer(_ question: String, yes: Bool) -> AsyncThrowingStream<TurnUpdate, Error> {
        AsyncThrowingStream { $0.finish() }
    }

    public func held() -> Conversation? { nil }
    public func forget() {}
    public func stopTurn() async {}
    public func liveChanges() -> AsyncThrowingStream<Int, Error>? { nil }
}

/// A transport that can also say what changed in the conversation after a mark, for the phone's copy (ADR-026).
public protocol ConversationServer: ChatTransport {
    func changes(after mark: ConversationMark) async throws -> ConversationChanges
}

/// Why a turn or a load did not work, in plain words.
public enum TransportError: Error, LocalizedError, Equatable {
    /// The backend no longer knows this phone's token. The app goes back to the welcome screen.
    case signedOut
    /// Marcel is still answering an earlier message; this one was not taken.
    case busy
    /// The backend could not be reached.
    case unreachable
    /// The connection broke and the turn could not be found again.
    case lost
    /// The message never reached Marcel: the backend's latest turn is an earlier one.
    case notDelivered
    /// An earlier try did reach Marcel after all, so the message was not sent again.
    case alreadyArrived
    /// The backend answered with a status the app does not expect.
    case refused(Int)
    /// The phone's Keychain could not give the app token just now. The phone stays paired and tries again later.
    case tokenUnreadable
    /// The backend did not take the message, and said why in its own words: a photo or file too large, or of a kind it
    /// does not take (MAR-242).
    case notTaken(String)

    /// What went wrong, naming the member's assistant where it is the one that did not answer. The home server stays
    /// "Marcel".
    public func sentence(assistant name: String) -> String {
        switch self {
        case .signedOut:
            String(localized: "This phone is no longer connected to Marcel. Ask for a new link to connect it again.",
                   bundle: .module)
        case .busy:
            String(localized: "\(name) was still answering an earlier message, so this one was not sent.",
                   bundle: .module)
        case .unreachable:
            String(localized: "\(name) is out of reach. Check that this phone is online, then try again.",
                   bundle: .module)
        case .lost: String(localized: "The connection broke and \(name)'s answer was lost.", bundle: .module)
        case .notDelivered: String(localized: "This message did not reach \(name).", bundle: .module)
        case .alreadyArrived: String(localized: "This message had already reached \(name).", bundle: .module)
        // The status as plain digits: a number would be written "1.234" in Dutch.
        case .refused(let status):
            String(localized: "Marcel's server could not take this (error \(String(status))).", bundle: .module)
        case .tokenUnreadable:
            String(localized: "This phone could not read its sign-in just now. It tries again by itself.", bundle: .module)
        case .notTaken(let why): why
        }
    }

    /// Whether it passes by itself, so the app tries again later: out of reach, or a Keychain that could not be read.
    public var passes: Bool { self == .unreachable || self == .tokenUnreadable }

    public var errorDescription: String? { sentence(assistant: Assistant.marcel.name) }
}

/// A stand-in for the backend: answers every message with the same canned text, word by word, with no network.
public struct CannedTransport: ChatTransport {
    /// How long before the first piece, so "thinking" can be seen.
    public var thinking: Duration
    /// How long between two pieces.
    public var between: Duration
    /// The whole reply to a message.
    public var reply: @Sendable (String) -> String
    /// The conversation so far.
    public var history: [ChatMessage]

    public init(thinking: Duration = .seconds(1), between: Duration = .milliseconds(60), history: [ChatMessage] = [],
                reply: @escaping @Sendable (String) -> String = CannedTransport.standInReply) {
        self.thinking = thinking
        self.between = between
        self.history = history
        self.reply = reply
    }

    /// Says plainly that nothing real is answering, so a canned reply is never mistaken for Marcel's.
    public static let standInReply: @Sendable (String) -> String = { said in
        // not shown: the demo build's stand-in, which nobody but a developer sees
        "Hello! I am **not connected** to your family's Marcel yet, so this is a canned reply.\n\n"
            + "You said: “\(said)”" // not shown: the demo build's stand-in
    }

    public func conversation() async throws -> Conversation { Conversation(messages: history, running: false) }
    public func earlier(before cursor: String) async throws -> Conversation { Conversation(messages: [], running: false) }

    public func has(_ ids: [String]) async throws -> Set<String> { Set(history.map(\.id)).intersection(ids) }

    public func follow() -> AsyncThrowingStream<TurnUpdate, Error> { AsyncThrowingStream { $0.finish() } }

    public func seen(_ runId: String) async {}

    public func send(_ text: String, attachments: [Attachment], id: String, earlier: [String])
        -> AsyncThrowingStream<TurnUpdate, Error> {
        let pieces = Self.pieces(of: reply(text))
        let thinking = thinking, between = between
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    var reply = Reply()
                    reply.apply(.runStarted(runId: "canned"))
                    try await Task.sleep(for: thinking)
                    for (index, piece) in pieces.enumerated() {
                        if index > 0 { try await Task.sleep(for: between) }
                        reply.apply(.text(messageId: "canned", delta: piece))
                        continuation.yield(.reply(reply))
                    }
                    reply.apply(.runFinished(interrupts: []))
                    continuation.yield(.reply(reply))
                    continuation.finish()
                } catch {
                    // Nobody is listening any more.
                    continuation.finish()
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    /// The reply cut after each run of spaces or line breaks, so the pieces add up to the reply exactly.
    static func pieces(of reply: String) -> [String] {
        var pieces: [String] = []
        var piece = ""
        for character in reply {
            if !character.isWhitespace, piece.last?.isWhitespace == true {
                pieces.append(piece)
                piece = ""
            }
            piece.append(character)
        }
        if !piece.isEmpty { pieces.append(piece) }
        return pieces
    }
}
