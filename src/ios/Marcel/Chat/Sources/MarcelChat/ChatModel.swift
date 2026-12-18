import AvatarKit
import Foundation
import MarcelCore
import Observation

/// The one conversation, as the screen shows it.
///
/// - The conversation comes from the backend (`reload`), on start and when the app comes back (`cameBack`). What it loads
///   replaces what is shown: the backend's ids differ from the ones used while a reply streamed in.
/// - Your message shows the moment you send it; Marcel's reply grows as it arrives. One reply at a time: while one
///   is arriving you can type the next message, but not send it.
/// - A message Marcel did not answer leaves the conversation and is kept on the phone (`unsent`), with the reason,
///   until it is sent again or dismissed. The backend keeps nothing of a failed turn (ADR-015).
@MainActor
@Observable
public final class ChatModel {
    /// What the small word under the avatar says. Nothing while Marcel is simply here.
    public enum Status: Equatable, Sendable {
        case here
        case answering
        case outOfReach
        case problem
    }

    public private(set) var messages: [ChatMessage]
    /// Messages Marcel did not answer, oldest first. Shown after the conversation.
    public private(set) var unsent: [UnsentMessage]
    /// What is in the text field.
    public var draft = ""
    public private(set) var status: Status = .here
    /// The backend no longer knows this phone. The app goes back to the welcome screen.
    public private(set) var signedOut = false
    /// The reply of the turn that is running, for the avatar. Nil between turns.
    private var current: Reply?
    private var answering = false
    /// What is listening to the backend's reply right now, so going away can stop it.
    @ObservationIgnored private var listening: Task<Void, Never>?
    /// Whether the backend surely has the turn, so letting go loses nothing: after a reply event, not before
    /// the first, not while reconnecting (the message may not have arrived), not while the phone answers Marcel.
    @ObservationIgnored private var backendHasIt = false
    /// The app went away before the backend surely had the turn: let go as soon as it has.
    @ObservationIgnored private var leaving = false
    /// The app is in the background, or has been since it was last in front.
    @ObservationIgnored private var away = false
    /// A load was asked for, or answered, while a reply was arriving: load once that reply is over.
    @ObservationIgnored private var missedALoad = false
    /// How many loads and turns were started, to tell whether a load was overtaken.
    @ObservationIgnored private var loadsStarted = 0
    @ObservationIgnored private var turnsStarted = 0

    /// The member's assistant (ADR-018), as last heard from the backend; Marcel until it says.
    public private(set) var assistant: Assistant
    public var assistantName: String { assistant.name }

    @ObservationIgnored private let transport: any ChatTransport
    @ObservationIgnored private let store: any UnsentStore
    @ObservationIgnored private let remember: (Assistant) -> Void
    /// Told each time the assistant is heard of, so the app's other screens follow.
    @ObservationIgnored var assistantChanged: (Assistant) -> Void = { _ in }
    /// How often the assistant was heard of, to tell whether a load was overtaken by a change.
    @ObservationIgnored private var timesHeard = 0
    @ObservationIgnored private let now: () -> Date

    /// `assistant` is what pairing kept (nil: Marcel); `remember` keeps a new name the backend gives on a load, so it
    /// shows at once after a restart.
    public init(transport: any ChatTransport, unsent: any UnsentStore = MemoryUnsentStore(),
                assistant: Assistant? = nil, remember: @escaping (Assistant) -> Void = { _ in },
                now: @escaping () -> Date = Date.init, messages: [ChatMessage] = []) {
        self.transport = transport
        self.store = unsent
        self.assistant = assistant ?? .marcel
        self.remember = remember
        self.now = now
        self.messages = messages
        self.unsent = unsent.load()
    }

    /// What the empty message field says: "Message Juno…".
    public var placeholder: String { "Message \(assistantName)…" }

    /// What VoiceOver reads for the message field.
    public var fieldLabel: String { "Message to \(assistantName)" }

    private var text: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }

    public var canSend: Bool { !answering && !text.isEmpty }

    /// Whether "Try again" works now: not while a reply is arriving.
    public var canRetry: Bool { !answering }

    public var statusWord: String? {
        switch status {
        case .here: nil
        case .answering: "answering"
        case .outOfReach: "out of reach"
        case .problem: "ran into a problem"
        }
    }

    /// The avatar's pose: thinking until something of the reply arrives, working on its laptop while a tool runs,
    /// talking while the words arrive.
    public var avatar: AvatarState {
        guard answering, let current else { return answering ? .thinking : .idle }
        if current.isUsingATool { return .working(1) }
        return current.hasContent ? .talking : .thinking
    }

    // MARK: Sending

    /// Sends what is in the field. The task it returns ends when the turn is over. Returns nil, and does nothing,
    /// when the field is empty or a reply is still arriving.
    @discardableResult
    public func send() -> Task<Void, Never>? {
        guard canSend else { return nil }
        let text = text
        draft = ""
        return start(text)
    }

    /// Sends an unsent message again; it leaves the unsent list. Nil while a reply is still arriving.
    @discardableResult
    public func tryAgain(_ id: String) -> Task<Void, Never>? {
        guard !answering, let message = unsent.first(where: { $0.id == id }), message.canTryAgain else { return nil }
        forget(id)
        return start(message.text)
    }

    /// Forgets an unsent message.
    public func dismiss(_ id: String) {
        forget(id)
        if unsent.isEmpty, status == .problem { status = .here }
    }

    private func forget(_ id: String) {
        unsent.removeAll { $0.id == id }
        store.save(unsent)
    }

    private func start(_ text: String) -> Task<Void, Never> {
        let asked = ChatMessage(author: .member, text: text, time: now())
        messages.append(asked)
        answering = true
        current = nil
        status = .answering
        turnsStarted += 1
        let task = Task {
            await run(text, asked: asked.id)
            await loadWhatWasMissed()
        }
        listening = task
        return task
    }

    // MARK: Going away

    /// The app went to the background. Stops listening to the reply, which closes the connection, so the backend
    /// knows nobody is watching: it finishes the turn on its own and announces it on the phone (PUSH-1). Without
    /// this the phone keeps the connection open for a while, and a short reply counts as seen. Nothing is lost:
    /// `cameBack` shows the reply as the backend finished it.
    public func wentAway() {
        away = true
        guard answering else { return }
        if backendHasIt { listening?.cancel() } else { leaving = true }
    }

    /// The app is in front again. After the background it shows what was added to the conversation meanwhile; when it
    /// was only covered for a moment (the notification centre, Face ID asking), it loads nothing.
    public func cameBack() async {
        guard away else { return }
        away = false
        // Back before the backend had the turn: keep listening to it.
        leaving = false
        // A reply still listened to goes on first. One let go of may not be tidied up yet: iOS can stop the app in
        // between.
        if answering {
            missedALoad = true
            await listening?.value
        } else {
            await reload()
        }
    }

    /// After a reply, the load that had to wait for it. Not in the background: coming back loads anyway.
    private func loadWhatWasMissed() async {
        guard missedALoad, !away else { return }
        // A task of its own: the one that listened may be cancelled, and its requests with it.
        await Task { await reload() }.value
    }

    private func run(_ text: String, asked: String) async {
        let started = now()
        let replyId = UUID().uuidString
        backendHasIt = false
        leaving = false
        do {
            for try await update in transport.send(text) {
                switch update {
                case .reconnecting:
                    backendHasIt = false
                    status = .outOfReach
                case .askingThePhone:
                    backendHasIt = false
                case .reply(let reply):
                    backendHasIt = true
                    status = .answering
                    show(reply, as: replyId, started: started)
                    if leaving { listening?.cancel() }
                }
            }
            if Task.isCancelled, current?.outcome == nil { return noLongerListening() }
            shown(current)
            switch current?.outcome {
            case .failed(let why, let code):
                keep(text, asked: asked, reply: replyId, reason: why, code: code, status: .problem)
            case .finished, .needsApproval: status = .here
            case nil: keep(text, asked: asked, reply: replyId, reason: sentence(TransportError.lost), status: .problem)
            }
        } catch _ where Task.isCancelled {
            return noLongerListening()
        } catch TransportError.signedOut {
            signedOut = true
        } catch TransportError.busy {
            keep(text, asked: asked, reply: replyId, reason: sentence(TransportError.busy), status: .problem)
            // Not in the background: a reply followed there counts as watched, and is not announced (PUSH-1).
            if !away {
                // Following only reads a turn the backend already has.
                backendHasIt = true
                await followTheRunningTurn()
            }
            noLongerListening(status: .problem)
            // Loaded after this turn, or on return when the app is in the background.
            missedALoad = true
        } catch {
            let away = (error as? TransportError) == .unreachable
            keep(text, asked: asked, reply: replyId, reason: sentence(error),
                 status: away ? .outOfReach : .problem)
        }
        answering = false
        current = nil
    }

    /// The app stopped listening. When the turn goes on at the backend, its reply is loaded on return.
    private func noLongerListening(status: Status = .here) {
        answering = false
        current = nil
        self.status = status
        // Shown as arriving no more: what arrives next is loaded on return.
        for at in messages.indices { messages[at].isArriving = false }
    }

    /// What went wrong, naming the assistant where it is the one that did not answer.
    private func sentence(_ error: Error) -> String {
        (error as? TransportError)?.sentence(assistant: assistantName) ?? error.localizedDescription
    }

    /// Puts the reply so far on screen, in place of what was shown of it.
    private func show(_ reply: Reply, as id: String, started: Date) {
        current = reply
        let at = messages.firstIndex { $0.id == id }
        guard reply.hasContent else {
            // A replay starts over from nothing.
            if let at { messages.remove(at: at) }
            return
        }
        let over = reply.outcome != nil
        let work = reply.steps.isEmpty
            ? nil : Work(steps: reply.steps.map(\.name), started: started, finished: over ? now() : nil)
        let row = ChatMessage(id: id, author: .marcel, text: reply.shownText(assistant: assistantName),
                              isArriving: !over, time: started, work: work, jobLines: reply.jobLines)
        if let at { messages[at] = row } else { messages.append(row) }
    }

    /// Takes the message and its reply out of the conversation and keeps the message as unsent.
    private func keep(_ text: String, asked: String, reply: String, reason: String, code: String? = nil,
                      status: Status) {
        messages.removeAll { $0.id == asked || $0.id == reply }
        unsent.append(UnsentMessage(text: text, reason: reason, code: code))
        store.save(unsent)
        self.status = status
    }

    /// When the backend is still busy with an earlier message: show that turn until it is over.
    private func followTheRunningTurn() async {
        let id = UUID().uuidString
        do {
            for try await case .reply(let reply) in transport.follow() { show(reply, as: id, started: now()) }
            shown(current)
        } catch {
            // The reload after this shows whatever the backend kept.
        }
    }

    /// Tells the backend the member has seen this reply's end, so it does not announce it (PUSH-3). Only a reply
    /// that has ended on screen: one the app let go of when it went away is announced. Not waited for: on a weak
    /// connection it can take long, and the member can write again meanwhile.
    private func shown(_ reply: Reply?) {
        guard let reply, reply.outcome != nil, !Task.isCancelled, let runId = reply.runId else { return }
        let transport = transport
        Task { await transport.seen(runId) }
    }

    /// The member's assistant as it is now, from a load or because the member just changed it.
    public func take(_ assistant: Assistant) {
        timesHeard += 1
        self.assistant = assistant
        remember(assistant)
        assistantChanged(assistant)
    }

    // MARK: Loading

    /// Loads the conversation from the backend and shows it in place of what was shown. Does nothing while a reply
    /// is arriving. When the backend is still writing a reply (the app was closed or away meanwhile), that reply is
    /// followed as it arrives, and the conversation is loaded again once it is complete.
    public func reload() async {
        // Back before the backend had the turn: keep listening to it.
        leaving = false
        guard !answering else {
            missedALoad = true
            return
        }
        missedALoad = false
        loadsStarted += 1
        let (load, turnsBefore, heardBefore) = (loadsStarted, turnsStarted, timesHeard)
        do {
            let loaded = try await transport.conversation()
            guard !answering else {
                missedALoad = true
                return
            }
            // A newer load answers, or answered, for this one.
            guard load == loadsStarted else { return }
            // A whole turn went by meanwhile, which this answer may not have.
            guard turnsBefore == turnsStarted else { return await reload() }
            messages = loaded.messages
            // A change saved while this load was on its way is newer than what the load says.
            if let assistant = loaded.assistant, timesHeard == heardBefore { take(assistant) }
            if status == .outOfReach { status = .here }
            // Not in the background: a reply followed there counts as watched, and is not announced (PUSH-1).
            if loaded.running, !away {
                answering = true
                status = .answering
                let following = Task {
                    await followTheRunningTurn()
                    noLongerListening()
                }
                listening = following
                // Following only reads a turn the backend already has.
                backendHasIt = true
                await following.value
                if following.isCancelled { await loadWhatWasMissed() } else { await reload() }
            }
        } catch TransportError.signedOut {
            signedOut = true
        } catch TransportError.unreachable {
            status = .outOfReach
        } catch {
            status = .problem
        }
    }
}
