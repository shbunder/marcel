import Foundation
import MarcelCore

/// A transport the test drives by hand: it records what was sent, and the test says each event of the reply.
final class HandTransport: ChatTransport, @unchecked Sendable {
    struct Broke: Error {}

    private let lock = NSLock()
    private var texts: [String] = []
    private var files: [[Attachment]] = []
    private var tries: [(id: String, earlier: [String])] = []
    private var turn: AsyncThrowingStream<TurnUpdate, Error>.Continuation?
    private var reply = Reply()
    /// What `conversation()` answers, in turn; the last one repeats.
    private var history: [Result<Conversation, Error>] = [.success(Conversation(messages: [], running: false))]
    private var loads = 0
    private var followed: [TurnUpdate] = []
    private var followings = 0
    private var stoppedListening = false
    private var turns = 0
    private var shown: [String] = []

    /// Every text sent, in order.
    var sent: [String] { lock.withLock { texts } }
    /// The photos and files each message was sent with, in order (MAR-242).
    var sentAttachments: [[Attachment]] { lock.withLock { files } }
    /// The bytes `attachment(at:)` gives, by address; one not here is refused.
    var stored: [String: Data] = [:]
    /// The addresses asked for.
    private var fetched: [String] = []
    var fetchedAddresses: [String] { lock.withLock { fetched } }
    /// The id each was sent under, and the ids of the tries before it.
    var sentAs: [(id: String, earlier: [String])] { lock.withLock { tries } }
    /// How often the conversation was loaded.
    var conversationLoads: Int { lock.withLock { loads } }
    /// How often a running reply was followed.
    var follows: Int { lock.withLock { followings } }
    /// While set, a followed reply goes on until nobody listens any more.
    var followingHangs = false
    /// While set, a followed reply is said by hand, as one that was sent.
    var followingIsByHand = false
    /// The app stopped listening to the reply before it was over: the backend sees its connection close.
    var letGo: Bool { lock.withLock { stoppedListening } }
    /// The turns the chat said it showed to their end, by run id: "r1" is the first message sent (PUSH-3).
    var seen: [String] { lock.withLock { shown } }

    /// The copy on the phone (MAR-141), and whether it was thrown away.
    var copy: Conversation?
    private(set) var copyIsForgotten = false

    func held() -> Conversation? { copy }

    /// While set, the transport has a live stream of changes (MAR-160), told by hand with `changed`.
    var isLive = false
    private var liveStreams: [AsyncThrowingStream<Int, Error>.Continuation] = []
    private var liveOpen = 0
    /// How often the live stream was opened.
    var liveOpens: Int { lock.withLock { liveStreams.count } }
    /// How many live streams are open now.
    var liveOpenNow: Int { lock.withLock { liveOpen } }

    func liveChanges() -> AsyncThrowingStream<Int, Error>? {
        guard isLive else { return nil }
        let (stream, continuation) = AsyncThrowingStream<Int, Error>.makeStream()
        continuation.onTermination = { [weak self] _ in
            guard let self else { return }
            lock.withLock { liveOpen -= 1 }
        }
        lock.withLock {
            liveStreams.append(continuation)
            liveOpen += 1
        }
        return stream
    }

    /// The backend tells the newest change number down the live stream that is open.
    func changed(_ number: Int) { lock.withLock { liveStreams.last }?.yield(number) }
    /// The live stream that is open ends: the connection dropped. With an error: it was refused.
    func liveDrops(_ error: Error? = nil) { lock.withLock { liveStreams.last }?.finish(throwing: error) }
    func forget() { copyIsForgotten = true }

    /// While set, saying a reply was shown hangs, as on a weak connection, until `answerSeen()`.
    var seenHangs = false
    private var waitingToBeSeen: [CheckedContinuation<Void, Never>] = []

    func seen(_ runId: String) async {
        let hangs = lock.withLock { shown.append(runId); return seenHangs }
        guard hangs else { return }
        await withCheckedContinuation { waiting in lock.withLock { waitingToBeSeen.append(waiting) } }
    }

    /// The backend finally takes the word that a reply was shown.
    func answerSeen() { for waiting in lock.withLock({ waitingToBeSeen }) { waiting.resume() } }

    /// What `conversation()` answers from now on.
    func conversationIs(_ rows: [ChatMessage], running: Bool = false, assistant: Assistant? = nil, older: String? = nil) {
        lock.withLock { history = [.success(Conversation(messages: rows, running: running, assistant: assistant, older: older))] }
    }
    /// Answers these, one load after the other.
    func conversationsAre(_ answers: [Conversation]) { lock.withLock { history = answers.map { .success($0) } } }
    func conversationFails(_ error: Error) { lock.withLock { history = [.failure(error)] } }
    /// What `follow()` replays.
    func latestTurnIs(_ updates: [TurnUpdate]) { lock.withLock { followed = updates } }

    /// Happens after a load was asked and before its answer arrives.
    var whileLoading: (@Sendable () async -> Void)?

    func conversation() async throws -> Conversation {
        let answer = lock.withLock {
            loads += 1
            return history.count > 1 ? history.removeFirst() : history[0]
        }
        await whileLoading?()
        // As a real request: one asked by a cancelled task fails.
        try Task.checkCancellation()
        return try answer.get()
    }

    /// The pages of older messages the backend gives, one for each request, the last one repeating (MAR-107).
    private var earlierAnswers: [Result<Conversation, Error>] = []
    private var askedBefore: [String] = []
    /// The cursors each older page was asked before, in order.
    var earlierCursors: [String] { lock.withLock { askedBefore } }

    func earlierPagesAre(_ pages: [([ChatMessage], String?)]) {
        lock.withLock { earlierAnswers = pages.map { .success(Conversation(messages: $0.0, running: false, older: $0.1)) } }
    }

    func earlierFails(_ error: Error) { lock.withLock { earlierAnswers = [.failure(error)] } }

    /// While set, an older page is answered only once `releaseEarlier()` is called, so a test can look at the screen first.
    var holdsEarlier = false
    private var heldEarlier: [CheckedContinuation<Void, Never>] = []

    func releaseEarlier() {
        let held = lock.withLock { () -> [CheckedContinuation<Void, Never>] in
            defer { heldEarlier = [] }
            return heldEarlier
        }
        for waiting in held { waiting.resume() }
    }

    func earlier(before cursor: String) async throws -> Conversation {
        let holds = lock.withLock { () -> Bool in
            askedBefore.append(cursor)
            return holdsEarlier
        }
        if holds {
            await withCheckedContinuation { waiting in lock.withLock { heldEarlier.append(waiting) } }
        }
        let answer = lock.withLock { () -> Result<Conversation, Error> in
            earlierAnswers.count > 1 ? earlierAnswers.removeFirst() : earlierAnswers[0]
        }
        try Task.checkCancellation()
        return try answer.get()
    }

    /// Messages the backend has further back than what `conversation()` gives.
    var furtherBack: Set<String> = []

    /// Happens after messages were looked up and before the answer arrives.
    var whileLookingUp: (@Sendable () async -> Void)?

    func has(_ ids: [String]) async throws -> Set<String> {
        await whileLookingUp?()
        return furtherBack.intersection(ids)
    }

    func attachment(at address: String) async throws -> Data {
        let data = lock.withLock {
            fetched.append(address)
            return stored[address]
        }
        guard let data else { throw TransportError.refused(404) }
        return data
    }

    func send(_ text: String, attachments: [Attachment], id: String, earlier: [String])
        -> AsyncThrowingStream<TurnUpdate, Error> {
        let (stream, continuation) = AsyncThrowingStream<TurnUpdate, Error>.makeStream()
        continuation.onTermination = { [weak self] ending in
            guard case .cancelled = ending, let self else { return }
            lock.withLock { stoppedListening = true }
        }
        lock.withLock {
            texts.append(text)
            files.append(attachments)
            tries.append((id, earlier))
            turn = continuation
            turns += 1
            reply = Reply()
            reply.apply(.runStarted(runId: "r\(turns)"))
        }
        return stream
    }

    private var answered: [(question: String, yes: Bool)] = []
    /// Every answer to a question, in order (MAR-10).
    var answers: [(question: String, yes: Bool)] { lock.withLock { answered } }

    func answer(_ question: String, yes: Bool) -> AsyncThrowingStream<TurnUpdate, Error> {
        let (stream, continuation) = AsyncThrowingStream<TurnUpdate, Error>.makeStream()
        lock.withLock {
            answered.append((question, yes))
            turn = continuation
            turns += 1
            reply = Reply()
            reply.apply(.runStarted(runId: "r\(turns)"))
        }
        return stream
    }

    func follow() -> AsyncThrowingStream<TurnUpdate, Error> {
        if followingIsByHand {
            let (stream, continuation) = AsyncThrowingStream<TurnUpdate, Error>.makeStream()
            lock.withLock {
                followings += 1
                turn = continuation
                reply = Reply()
            }
            return stream
        }
        let updates = lock.withLock { followings += 1; return followed }
        return AsyncThrowingStream { continuation in
            continuation.onTermination = { [weak self] ending in
                guard case .cancelled = ending, let self else { return }
                lock.withLock { stoppedListening = true }
            }
            for update in updates { continuation.yield(update) }
            if !followingHangs { continuation.finish() }
        }
    }

    private func apply(_ event: AGUIEvent) {
        let (continuation, now) = lock.withLock { () -> (AsyncThrowingStream<TurnUpdate, Error>.Continuation?, Reply) in
            reply.apply(event)
            return (turn, reply)
        }
        continuation?.yield(.reply(now))
    }

    /// The turn starts: nothing to show yet.
    func start() { lock.withLock { turn }?.yield(.reply(lock.withLock { reply })) }
    /// The next words of the reply arrive.
    func say(_ piece: String, message: String = "m1") { apply(.text(messageId: message, delta: piece)) }
    /// Marcel starts using a tool.
    func useTool(_ name: String) { apply(.toolStarted(id: name, name: name)) }
    /// The tool's result is in.
    func toolDone(_ name: String) { apply(.toolResult(id: name)) }
    /// The backend's own line for a job added or cancelled (JOB-3).
    func jobLine(_ text: String) { apply(.jobLine(text: text)) }
    /// Marcel offered one of the member's connections (MAR-8).
    func offer(_ offer: ConnectionOffer) { apply(.connectionOffer(offer)) }
    /// Marcel showed a card (MAR-227).
    func show(_ card: A2UICard) { apply(.card(card)) }
    /// Marcel wrote a note: the backend's "remembered" mark (MAR-240).
    func remembered(_ mark: Remembered) { apply(.remembered(mark)) }
    /// Marcel asked the phone; the transport answers it and posts the answer.
    func askThePhone() { lock.withLock { turn }?.yield(.askingThePhone) }
    /// The connection broke; the transport tries to get the turn back.
    func reconnecting() { lock.withLock { turn }?.yield(.reconnecting) }
    /// The replay after a reconnect starts over from the first event.
    func replayFromTheStart() {
        lock.withLock {
            reply = Reply()
            reply.apply(.runStarted(runId: "r\(turns)"))
        }
        start()
    }

    /// The turn's end arrives, but the stream stays open a moment longer.
    func end() { apply(.runFinished(interrupts: [])) }

    /// The stream closes without the turn's end, as when the connection is cut and the turn cannot be found again.
    func hangUp() { lock.withLock { turn }?.finish() }

    /// The turn is over.
    func finish() {
        apply(.runFinished(interrupts: []))
        lock.withLock { turn }?.finish()
    }

    /// The card the turn asks with by default.
    static let mailCard = Approval(id: "int-send_mail", sentence: [.words("Send "), .value("Dinner"), .words("?")],
                                   button: "Send", details: [.init(name: "text", value: "Friday?")])

    /// The turn waits for the member's yes.
    func askApproval(_ card: Approval = HandTransport.mailCard) {
        apply(.runFinished(interrupts: [card]))
        lock.withLock { turn }?.finish()
    }

    /// The turn failed on the backend (RUN_ERROR).
    func fail(_ message: String, code: String? = "failed", tryAgainAt: Date? = nil) {
        apply(.runError(message: message, code: code, tryAgainAt: tryAgainAt))
        lock.withLock { turn }?.finish()
    }

    /// How often the chat asked the backend to stop the running turn (MAR-259).
    var stops: Int { lock.withLock { stopsAsked } }
    private var stopsAsked = 0

    /// As the backend does: the turn ends as stopped, with what was written so far.
    func stopTurn() async {
        lock.withLock { stopsAsked += 1 }
        apply(.runStopped)
        lock.withLock { turn }?.finish()
    }

    /// The turn could not be followed: the transport throws.
    func breakOff(_ error: Error = Broke()) { lock.withLock { turn }?.finish(throwing: error) }
}
