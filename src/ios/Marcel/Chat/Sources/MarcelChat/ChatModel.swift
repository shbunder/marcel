import AvatarKit
import Foundation
import MarcelCore
import Observation

/// The one conversation, as the screen shows it.
///
/// - The conversation comes from the backend (`reload`), on start and when the app comes back (`cameBack`). What it loads
///   replaces what is shown: the backend's ids differ from the ones used while a reply streamed in. A load that fails
///   is tried again while the app is in front, and after the next reply (MAR-102). So it is after a message that found
///   the home server out of reach (MAR-116).
/// - It opens on the copy this phone keeps (MAR-141), so it can be read before the backend answers or without it.
/// - While the app is in front it keeps the backend's live stream open (`watch`), and loads on each change it tells:
///   what is said on another of the member's phones shows here by itself (MAR-160).
/// - Your message shows the moment you send it; Marcel's reply grows as it arrives. One reply at a time: while one
///   is arriving you can type the next message, but not send it. You can stop it instead (MAR-259): what was written
///   stays, marked as stopped, and the next message can go.
/// - A message Marcel did not answer leaves the conversation and is kept on the phone (`unsent`), with the reason,
///   until it is sent again or dismissed. The backend keeps nothing of a failed turn (ADR-015).
/// - It is kept from before the first try (`sending`), so it is there when the app closes meanwhile (MAR-98). The phone
///   lets go of it once its turn ended well, or the conversation the backend gives holds it.
/// - One that still waits there for the phone's answer is not let go of: it shows as unsent, not in the conversation as
///   well, and "Try again" asks the phone afresh and goes on with it (MAR-113).
@MainActor
@Observable
public final class ChatModel {
    /// How Marcel is. The small word under the avatar says it, except out of reach: that is a sentence of its own.
    public enum Status: Equatable, Sendable {
        case here
        case answering
        case outOfReach
        case problem
    }

    public private(set) var messages: [ChatMessage]
    /// Where the messages not yet shown begin; nil once the very first message is shown (MAR-107).
    public private(set) var olderCursor: String?
    /// The row the conversation scrolls to, once: "Show in the conversation" on a note (MAR-240). The screen sets it back.
    public var shownRow: String?
    /// Whether the last request for older messages failed. The top of the conversation then offers to try again.
    public private(set) var earlierFailed = false
    /// Whether older messages are being asked for now.
    @ObservationIgnored private var loadingEarlier = false
    /// How many pages of older messages came in, each time with new messages above the ones shown (MAR-107).
    public private(set) var earlierArrivals = 0
    /// Messages Marcel did not answer, oldest first. Shown after the conversation.
    public private(set) var unsent: [UnsentMessage]
    /// Messages sent whose turn this phone has not seen the end of. Kept on the phone like `unsent`, not shown as such.
    @ObservationIgnored private var sending: [UnsentMessage] = []
    /// The phone is disconnected: nothing is kept any more.
    @ObservationIgnored private var disconnected = false
    /// What is in the text field.
    public var draft = ""
    /// The photos and files in the message box, to go with the next message (MAR-242).
    public private(set) var attachments: [Attachment] = []
    /// Why the last photo or file could not be added, in plain words; nil once the box changes again.
    public private(set) var attachmentProblem: String?
    /// The bytes of photos fetched from the backend, by address, so scrolling back does not fetch them again.
    @ObservationIgnored private let fetched = NSCache<NSString, NSData>()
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
    /// A load was asked for and none has worked since: load once the reply that is arriving is over.
    @ObservationIgnored private var missedALoad = false
    /// The backend's live stream of changes, kept open while the app is in front (MAR-160).
    @ObservationIgnored private var watching: Task<Void, Never>?
    /// The wait before the next try of a load that failed.
    @ObservationIgnored private var nextTry: Task<Void, Never>?
    /// How many loads failed in a row, for how long to wait.
    @ObservationIgnored private var failedLoads = 0
    /// What `status` says is about a load that failed, not about a message.
    @ObservationIgnored private var statusIsOfALoad = false
    /// How many loads and turns were started, to tell whether a load was overtaken.
    @ObservationIgnored private var loadsStarted = 0
    @ObservationIgnored private var turnsStarted = 0

    /// iOS's question about notifications, waiting for the first message Marcel answers (MAR-208).
    @ObservationIgnored private var question: (any NotificationQuestion)?
    /// Whether Marcel answered a message since the app started.
    @ObservationIgnored private var answeredOne = false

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
    @ObservationIgnored private let pause: @Sendable (Duration) async throws -> Void
    @ObservationIgnored private let waitForTheLimit: @Sendable (Duration) async throws -> Void
    /// Waits for the moment a message kept at the daily limit can be sent again, while the app is open.
    @ObservationIgnored private var limitWatch: Task<Void, Never>?

    /// `assistant` is what pairing kept (nil: Marcel); `remember` keeps a new name the backend gives on a load, so it
    /// shows at once after a restart. `pause` waits between two tries to load the conversation; `waitForTheLimit`
    /// waits until the family's new day, when a message kept at the daily limit can be sent again.
    public init(transport: any ChatTransport, unsent: any UnsentStore = MemoryUnsentStore(),
                assistant: Assistant? = nil, remember: @escaping (Assistant) -> Void = { _ in },
                now: @escaping () -> Date = Date.init, messages: [ChatMessage] = [],
                pause: @escaping @Sendable (Duration) async throws -> Void = { try await Task.sleep(for: $0) },
                waitForTheLimit: @escaping @Sendable (Duration) async throws -> Void = { try await Task.sleep(for: $0) }) {
        self.transport = transport
        self.store = unsent
        self.assistant = assistant ?? .marcel
        self.remember = remember
        self.now = now
        self.pause = pause
        self.waitForTheLimit = waitForTheLimit
        self.messages = messages
        self.unsent = unsent.load()
        openOnTheCopy()
        liftLimits()
    }

    /// A message kept at the daily limit can be sent again from the family's new day on (MAR-205): looked at on start,
    /// on every load and return, and at that moment itself while the app is open.
    private func liftLimits() {
        guard !disconnected else { return }
        var lifted = false
        for at in unsent.indices where unsent[at].liftLimit(at: now()) { lifted = true }
        if lifted { save() }
        limitWatch?.cancel()
        let next = unsent.filter { !$0.canTryAgain }.compactMap(\.tryAgainAt).min()
        guard let next else { return }
        let wait = Duration.seconds(max(0, next.timeIntervalSince(now())))
        limitWatch = Task { [weak self, waitForTheLimit] in
            guard (try? await waitForTheLimit(wait)) != nil, !Task.isCancelled else { return }
            self?.liftLimits()
        }
    }

    /// When the family's new day begins, as far as the phone knows: for a backend that does not say.
    private var nextDay: Date {
        let calendar = Calendar.current
        return calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: now())) ?? now()
    }

    /// Shows what this phone holds of the conversation, before the backend answers and also while it is out of reach
    /// (MAR-141). A kept message that is in it reached the backend, so it is not shown as unsent as well.
    private func openOnTheCopy() {
        guard let held = transport.held() else { return }
        messages = held.messages
        olderCursor = held.older
        let there = Set(held.messages.map(\.id))
        guard unsent.contains(where: { !there.isDisjoint(with: $0.ids) }) else { return }
        unsent.removeAll { !there.isDisjoint(with: $0.ids) }
        save()
    }

    /// What the empty message field says: "Message Juno…".
    public var placeholder: String { String(localized: "Message \(assistantName)…", bundle: .module) }

    /// What VoiceOver reads for the message field.
    public var fieldLabel: String { String(localized: "Message to \(assistantName)", bundle: .module) }

    private var text: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }

    public var canSend: Bool { !answering && (!text.isEmpty || !attachments.isEmpty) }

    /// Whether Stop stands in place of Send: while a reply is arriving (MAR-259).
    public var canStop: Bool { answering }

    /// Whether "Try again" works now: not while a reply is arriving.
    public var canRetry: Bool { !answering }

    /// A reply is arriving, or older messages are loading: the conversation's own work, which a pull-up waits for (BAR-1).
    public var isBusy: Bool { answering || loadingEarlier }

    /// The question whose answer is on its way (MAR-10): its card's buttons wait, so a second tap sends nothing.
    public private(set) var answeringQuestion: String?

    /// Whether a card's Yes and No work now: not while a reply is arriving.
    public var canAnswer: Bool { !answering }

    /// What the small word under the avatar says. Nothing while Marcel is simply here, and nothing out of reach: the
    /// sentence says it then (`outOfReachLine`), once (MAR-208).
    public var statusWord: String? {
        switch status {
        case .here, .outOfReach: nil
        case .answering: String(localized: "answering", bundle: .module)
        case .problem: String(localized: "ran into a problem", bundle: .module)
        }
    }

    /// Out of reach, in plain words, so a conversation opened on the phone's copy does not look like all there is
    /// (MAR-208). Every way out of reach tries again by itself. The home server, so not the assistant's name.
    public var outOfReachLine: String? {
        status == .outOfReach
            ? String(localized: "Can't reach Marcel at home. Your messages are safe. Trying again.", bundle: .module) : nil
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
        let (text, attachments) = (text, attachments)
        draft = ""
        self.attachments = []
        attachmentProblem = nil
        return start(text, attachments: attachments)
    }

    /// A card's button was tapped (MAR-227): its words go in the field, in place of what was there, for the member
    /// to send or change. Nothing is sent.
    public func fill(_ words: String) {
        draft = words
    }

    // MARK: Photos and files

    /// Puts a photo or file in the message box, to go with the next message (MAR-242). One the backend would refuse (a
    /// kind it does not take, too large, one too many) is not added: `attachmentProblem` says why, in its words.
    public func add(_ attachment: Attachment) {
        if attachments.count >= Attachment.most {
            attachmentProblem = Attachment.tooMany
        } else if let refusal = attachment.refusal {
            attachmentProblem = refusal
        } else {
            attachments.append(attachment)
            attachmentProblem = nil
        }
    }

    /// Says why a photo or file could not be added, such as one that could not be read.
    public func couldNotAdd(_ why: String) {
        attachmentProblem = why
    }

    /// Takes a photo or file out of the message box: the cross on its thumbnail.
    public func remove(_ id: String) {
        attachments.removeAll { $0.id == id }
        attachmentProblem = nil
    }

    /// The bytes of a photo or file of a message, to show it: its own while it is on this phone, else fetched from the
    /// backend by its address, once. Nil when it cannot be had now.
    public func bytes(of attachment: Attachment) async -> Data? {
        if let data = attachment.data { return data }
        guard let address = attachment.address, !disconnected else { return nil }
        if let kept = fetched.object(forKey: address as NSString) { return kept as Data }
        guard let data = try? await transport.attachment(at: address) else { return nil }
        fetched.setObject(data as NSData, forKey: address as NSString)
        return data
    }

    /// Asks the backend to stop the reply that is arriving (MAR-259). The reply then ends as stopped, with what was
    /// written so far, and the field can send again. The task it returns ends once the backend answered. Nil, and
    /// nothing, while no reply is arriving.
    @discardableResult
    public func stop() -> Task<Void, Never>? {
        guard canStop else { return nil }
        let transport = transport
        return Task { await transport.stopTurn() }
    }

    /// Sends an unsent message again; it leaves the unsent list. Nil while a reply is still arriving.
    @discardableResult
    public func tryAgain(_ id: String) -> Task<Void, Never>? {
        guard !answering, let message = unsent.first(where: { $0.id == id }), message.canTryAgain else { return nil }
        unsent.removeAll { $0.id == id }
        return start(message.text, attachments: message.attachments ?? [], earlier: message.ids)
    }

    /// Forgets an unsent message.
    public func dismiss(_ id: String) {
        unsent.removeAll { $0.id == id }
        save()
        if unsent.isEmpty, status == .problem { status = .here }
    }

    /// The phone is disconnected: the unsent messages and the copy of the conversation go, and a message still being
    /// sent is not kept either. `keepingUnsent`: the home server refused the phone, and the member's unsent messages
    /// stay on it, for them only, until someone else pairs (MAR-205).
    func forgetEverything(keepingUnsent: Bool = false) {
        disconnected = true
        listening?.cancel()
        nextTry?.cancel()
        attachments = []
        fetched.removeAllObjects()
        stopWatching()
        limitWatch?.cancel()
        if !keepingUnsent { store.save([]) }
        transport.forget()
    }

    private func save() {
        guard !disconnected else { return }
        store.save(unsent + sending)
    }

    /// `earlier`: the ids this text was sent under before. Each try has its own: the backend takes an id it knows for
    /// a message to answer again.
    private func start(_ text: String, attachments: [Attachment] = [], earlier: [String]? = nil) -> Task<Void, Never> {
        let message = UnsentMessage(text: text, reason: sentence(TransportError.unreachable), earlier: earlier,
                                    attachments: attachments)
        messages.append(ChatMessage(id: message.id, author: .member, text: text, time: now(), attachments: attachments))
        sending.append(message)
        save()
        answering = true
        current = nil
        status = .answering
        statusIsOfALoad = false
        turnsStarted += 1
        let task = Task {
            await run(message)
            await loadWhatWasMissed()
        }
        listening = task
        return task
    }

    // MARK: Answering a question

    /// Sends the member's yes or no to the question on a card (MAR-10). The task it returns ends when the turn is over,
    /// after which the conversation is loaded again, so the card shows what the backend says was answered. Nil, and
    /// nothing sent, while a reply is arriving, an answer is on its way, or the question is not open.
    @discardableResult
    public func answer(_ question: String, yes: Bool) -> Task<Void, Never>? {
        guard !answering, let row = messages.first(where: { $0.approvals.contains { $0.id == question && $0.isOpen } })
        else { return nil }
        answeringQuestion = question
        answering = true
        current = nil
        status = .answering
        statusIsOfALoad = false
        turnsStarted += 1
        let task = Task {
            await carryOut(question, yes: yes, under: row.id)
            answeringQuestion = nil
            // What the backend did with it, whatever was heard of it here.
            missedALoad = true
            await loadWhatWasMissed()
        }
        listening = task
        return task
    }

    private func carryOut(_ question: String, yes: Bool, under row: String) async {
        let started = now()
        let replyId = UUID().uuidString
        backendHasIt = false
        leaving = false
        do {
            for try await update in transport.answer(question, yes: yes) {
                switch update {
                case .reconnecting:
                    backendHasIt = false
                    status = .outOfReach
                case .askingThePhone:
                    backendHasIt = false
                case .reply(let reply):
                    // The backend took the answer: the card shows it, with no buttons.
                    if current == nil { mark(question, in: row, yes ? .yes : .no) }
                    backendHasIt = true
                    status = .answering
                    show(reply, as: replyId, started: started)
                    if leaving { listening?.cancel() }
                }
            }
            if Task.isCancelled, current?.outcome == nil { return noLongerListening() }
            shown(current)
            if case .failed(let why, _) = current?.outcome {
                say(why, in: replyId, started: started)
                status = .problem
            } else {
                status = .here
                if current != nil { answered() }
            }
        } catch _ where Task.isCancelled {
            return noLongerListening()
        } catch TransportError.signedOut {
            signedOut = true
        } catch {
            // Answered before, perhaps on another phone, or by an earlier try: the load after this shows it.
            status = (error as? TransportError)?.passes == true ? .outOfReach : .problem
            if status == .outOfReach { tryAgainLater() }
        }
        answering = false
        current = nil
    }

    /// The card of this question in this row, as answered.
    private func mark(_ question: String, in row: String, _ answer: Approval.Answer) {
        guard let at = messages.firstIndex(where: { $0.id == row }),
              let card = messages[at].approvals.firstIndex(where: { $0.id == question }) else { return }
        messages[at].approvals[card].answer = answer
    }

    /// The backend's sentence for a turn that failed, in the reply's place.
    private func say(_ sentence: String, in row: String, started: Date) {
        if let at = messages.firstIndex(where: { $0.id == row }) {
            let text = messages[at].text
            messages[at].text = text.isEmpty ? sentence : text + "\n\n" + sentence
        } else {
            messages.append(ChatMessage(id: row, author: .marcel, text: sentence, time: started))
        }
    }

    // MARK: Going away

    /// The app went to the background. Stops listening to the reply, which closes the connection, so the backend
    /// knows nobody is watching: it finishes the turn on its own and announces it on the phone (PUSH-1). Without
    /// this the phone keeps the connection open for a while, and a short reply counts as seen. Nothing is lost:
    /// `cameBack` shows the reply as the backend finished it.
    public func wentAway() {
        away = true
        nextTry?.cancel()
        stopWatching()
        guard answering else { return }
        if backendHasIt { listening?.cancel() } else { leaving = true }
    }

    /// The app is in front again. After the background it shows what was added to the conversation meanwhile; when it
    /// was only covered for a moment (the notification centre, Face ID asking), it loads nothing.
    public func cameBack() async {
        guard away else { return }
        away = false
        failedLoads = 0
        liftLimits()
        watch()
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

    private func run(_ message: UnsentMessage) async {
        let started = now()
        let replyId = UUID().uuidString
        backendHasIt = false
        leaving = false
        do {
            let turn = transport.send(message.text, attachments: message.attachments ?? [], id: message.id,
                                      earlier: message.earlier ?? [])
            for try await update in turn {
                switch update {
                case .reconnecting:
                    backendHasIt = false
                    status = .outOfReach
                case .askingThePhone:
                    backendHasIt = false
                case .reply(let reply):
                    if current == nil { arrived(message.id) }
                    backendHasIt = true
                    status = .answering
                    show(reply, as: replyId, started: started)
                    if leaving { listening?.cancel() }
                }
            }
            if Task.isCancelled, current?.outcome == nil { return noLongerListening() }
            shown(current)
            if current?.outcome == nil {
                keep(message.id, reply: replyId, reason: sentence(TransportError.lost), status: .problem)
            } else {
                status = .here
                ended(message.id, reply: replyId)
            }
        } catch _ where Task.isCancelled {
            return noLongerListening()
        } catch TransportError.signedOut {
            signedOut = true
        } catch TransportError.busy {
            keep(message.id, reply: replyId, reason: sentence(TransportError.busy), status: .problem)
            // Not in the background: a reply followed there counts as watched, and is not announced (PUSH-1).
            if !away {
                // Following only reads a turn the backend already has.
                backendHasIt = true
                await followTheRunningTurn()
            }
            // What it was busy with can be an earlier try of this very message.
            noLongerListening(status: unsent.isEmpty ? .here : .problem)
            // Loaded after this turn, or on return when the app is in the background.
            missedALoad = true
        } catch TransportError.notTaken(let why) {
            // A photo or file the backend does not take: sending it again cannot help (MAR-242).
            keep(message.id, reply: replyId, reason: why, code: UnsentMessage.notTaken, status: .problem)
        } catch TransportError.alreadyArrived {
            // The conversation, loaded after this, shows it where it was said, with its answer.
            settled(message.id)
            status = .here
            missedALoad = true
        } catch {
            let outOfReach = (error as? TransportError)?.passes == true
            keep(message.id, reply: replyId, reason: sentence(error), status: outOfReach ? .outOfReach : .problem)
            // So that "out of reach" goes away by itself (MAR-116). A load that was missed comes right after this turn.
            if outOfReach, !missedALoad { tryAgainLater() }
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
        let row = ChatMessage(id: id, author: .marcel, text: reply.shownText, isArriving: !over, time: started,
                              work: work, jobLines: reply.jobLines, approvals: reply.approvals,
                              stopped: reply.outcome == .stopped, offers: reply.offers, cards: reply.cards,
                              remembered: reply.remembered)
        if let at { messages[at] = row } else { messages.append(row) }
    }

    /// Takes the message and its reply out of the conversation and shows the message as unsent.
    private func keep(_ id: String, reply: String, reason: String, code: String? = nil, tryAgainAt: Date? = nil,
                      status: Status) {
        messages.removeAll { $0.id == id || $0.id == reply }
        guard let at = sending.firstIndex(where: { $0.id == id }) else { return }
        var message = sending.remove(at: at)
        (message.reason, message.code, message.tryAgainAt) = (reason, code, tryAgainAt)
        unsent.append(message)
        save()
        self.status = status
        if tryAgainAt != nil { liftLimits() }
    }

    /// The backend has the message, so it is not out of reach: what to say if its answer is never seen.
    private func arrived(_ id: String) {
        guard let at = sending.firstIndex(where: { $0.id == id }) else { return }
        sending[at].reason = sentence(TransportError.lost)
        save()
    }

    /// The turn of this message is over, as `current` says.
    private func ended(_ id: String, reply: String) {
        switch current?.outcome {
        case .failed(let why, let code):
            let limited = code == UnsentMessage.dailyLimit
            keep(id, reply: reply, reason: why, code: code, tryAgainAt: limited ? current?.tryAgainAt ?? nextDay : nil,
                 status: .problem)
        case .finished, .needsApproval:
            settled(id)
            answered()
        case .stopped:
            // The backend kept the message and what was written of its answer.
            settled(id)
        case nil: break
        }
    }

    // MARK: Notifications

    /// Has iOS ask whether Marcel may send notifications (PUSH-1) after the first message Marcel answers, not on
    /// opening: a member who only opened the app has not seen what a notification would be for (MAR-208). When they
    /// answered it before, it goes on at once: iOS shows nothing then, and the phone's address can have changed.
    /// Returns at once; nothing of the conversation waits for it.
    public func ask(_ question: any NotificationQuestion) {
        Task {
            if await question.answeredBefore() || answeredOne {
                await question.ask()
            } else {
                self.question = question
            }
        }
    }

    private func answered() {
        answeredOne = true
        guard let question else { return }
        self.question = nil
        Task { await question.ask() }
    }

    /// The backend has the message for good: the phone need not keep it.
    private func settled(_ id: String) {
        sending.removeAll { $0.id == id }
        save()
    }

    /// The ids of the messages the backend has: those it just gave, and those of kept messages further back. A reply
    /// with many tool steps can fill all it gives. Not the one that waits for the phone's answer.
    private func arrived(with loaded: Conversation) async -> Set<String> {
        var given = Set(loaded.messages.map(\.id))
        let missing = (unsent + sending).filter { given.isDisjoint(with: $0.ids) }.flatMap(\.ids)
        if let waiting = loaded.waiting { given.remove(waiting.asked) }
        guard !missing.isEmpty, !loaded.running else { return given }
        // When it cannot be asked, they stay kept. "Try again" looks them up before it sends.
        return given.union((try? await transport.has(missing)) ?? [])
    }

    /// Lets go of every kept message the backend has. Another, while Marcel is not answering, was not answered: it
    /// shows as unsent. While Marcel is, it stays in the conversation.
    private func settle(_ there: Set<String>, running: Bool) {
        let kept = unsent + sending
        unsent.removeAll { !there.isDisjoint(with: $0.ids) }
        sending.removeAll { !there.isDisjoint(with: $0.ids) }
        if running {
            sending.forEach(showAsked)
        } else {
            unsent += sending
            sending = []
        }
        if unsent + sending != kept { save() }
        if unsent.isEmpty, status == .problem { status = .here }
    }

    /// Takes a kept message that waits for the phone's answer, and what Marcel said for it so far, out of the
    /// conversation. While Marcel is answering, that can be what it works on: the message shows as being answered.
    private func takeOut(_ waiting: WaitingForThePhone?, running: Bool) {
        guard let waiting, (unsent + sending).contains(where: { $0.ids.contains(waiting.asked) }) else { return }
        messages.removeAll { $0.id == waiting.asked || $0.id == waiting.row }
        if running { recognise(waiting.asked) }
    }

    /// When the turn by this id is that of a kept message, shows the message in the conversation, as one being
    /// answered: the backend adds it there only once the turn is over. Gives the message's id.
    @discardableResult
    private func recognise(_ runId: String?) -> String? {
        guard let runId else { return nil }
        if let at = unsent.firstIndex(where: { $0.ids.contains(runId) }) { sending.append(unsent.remove(at: at)) }
        guard let message = sending.first(where: { $0.ids.contains(runId) }) else { return nil }
        showAsked(message)
        return message.id
    }

    /// Puts a message being answered in the conversation, unless it is there.
    private func showAsked(_ message: UnsentMessage) {
        showAsked(message.id, message.text, attachments: message.attachments ?? [])
    }

    private func showAsked(_ id: String, _ text: String, attachments: [Attachment] = []) {
        guard !messages.contains(where: { $0.id == id }) else { return }
        // With a time: without one, the day line of its answer would come between the two.
        messages.append(ChatMessage(id: id, author: .member, text: text, time: now(), attachments: attachments))
    }

    /// When the backend is still busy with an earlier message: show that turn until it is over.
    private func followTheRunningTurn() async {
        let id = UUID().uuidString
        var asked: String?
        do {
            for try await case .reply(let reply) in transport.follow() {
                asked = asked ?? recognise(reply.runId)
                // Sent from another phone: the turn says itself what it answers (MAR-103).
                if asked == nil, let question = reply.asked {
                    showAsked(question.id, question.text, attachments: question.attachments)
                }
                show(reply, as: id, started: now())
            }
            shown(current)
            if let asked { ended(asked, reply: id) }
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
        // A change saved meanwhile is not the assistant of whoever paired after this member (MAR-117).
        guard !disconnected else { return }
        timesHeard += 1
        self.assistant = assistant
        remember(assistant)
        assistantChanged(assistant)
    }

    // MARK: Loading

    /// Adds the page of messages before the ones shown (MAR-107). Asked for when the member scrolls to the top, and
    /// again by "Try again". Nothing is asked while one is on its way, or when none is left.
    public func showEarlier() async {
        guard let cursor = olderCursor, !loadingEarlier, !disconnected else { return }
        loadingEarlier = true
        defer { loadingEarlier = false }
        do {
            let page = try await transport.earlier(before: cursor)
            // Disconnected or reloaded meanwhile: the page is of another conversation, or of a stale one.
            guard !disconnected, olderCursor == cursor else { return }
            let shown = Set(messages.map(\.id))
            let added = page.messages.filter { !shown.contains($0.id) }
            messages = added + messages
            if !added.isEmpty { earlierArrivals += 1 }
            olderCursor = page.older
            earlierFailed = false
        } catch TransportError.signedOut {
            signedOut = true
        } catch {
            earlierFailed = true
        }
    }

    /// "Show in the conversation" on a note (MAR-240): the reply with its "remembered" mark, the one of `mark` when it is
    /// shown, else the newest that wrote this note. Older pages are loaded until one is found, or none is left. False
    /// when the conversation holds none, as for a note whose mark the phone's copy never had.
    @discardableResult
    public func showRemembered(note: String, mark: String?) async -> Bool {
        while true {
            if let row = Self.row(of: note, mark: mark, in: messages) {
                shownRow = row
                return true
            }
            guard let before = olderCursor else { return false }
            await showEarlier()
            // A page that did not come, or brought nothing new: no more to look in now.
            if earlierFailed || olderCursor == before { return false }
        }
    }

    static func row(of note: String, mark: String?, in messages: [ChatMessage]) -> String? {
        if let mark, let row = messages.last(where: { $0.remembered.contains { $0.id == mark } }) { return row.id }
        return messages.last { $0.remembered.contains { $0.note == note } }?.id
    }

    /// Loads the conversation from the backend and shows it in place of what was shown. Does nothing while a reply
    /// is arriving. When the backend is still writing a reply (the app was closed or away meanwhile), that reply is
    /// followed as it arrives, and the conversation is loaded again once it is complete.
    public func reload() async {
        // The token may already be that of whoever paired after this member.
        guard !disconnected else { return }
        liftLimits()
        watch()
        // Back before the backend had the turn: keep listening to it.
        leaving = false
        missedALoad = true
        guard !answering else { return }
        nextTry?.cancel()
        loadsStarted += 1
        let (load, turnsBefore, heardBefore) = (loadsStarted, turnsStarted, timesHeard)
        do {
            let loaded = try await transport.conversation()
            // Disconnected meanwhile: what follows would ask with the next member's token (MAR-117).
            guard !disconnected else { return }
            let arrived = await arrived(with: loaded)
            guard !disconnected, !answering else { return }
            // A newer load answers, or answered, for this one.
            guard load == loadsStarted else { return }
            // A whole turn went by meanwhile, which this answer may not have.
            guard turnsBefore == turnsStarted else { return await reload() }
            missedALoad = false
            // The older pages already shown stay in front, so the place does not jump (MAR-107). Only when they do not
            // join up with the newest messages (more arrived than one load brings) are they dropped, never a gap kept.
            let kept = keptAbove(loaded.messages)
            messages = kept + loaded.messages
            if kept.isEmpty { olderCursor = loaded.older }
            earlierFailed = false
            takeOut(loaded.waiting, running: loaded.running)
            settle(arrived, running: loaded.running)
            // A change saved while this load was on its way is newer than what the load says.
            if let assistant = loaded.assistant, timesHeard == heardBefore { take(assistant) }
            if status == .outOfReach || statusIsOfALoad { status = .here }
            statusIsOfALoad = false
            failedLoads = 0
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
        } catch {
            // A newer load answers for this one, or the reply that is arriving has its own word and loads after it.
            guard load == loadsStarted, !answering else { return }
            status = (error as? TransportError)?.passes == true ? .outOfReach : .problem
            statusIsOfALoad = true
            tryAgainLater()
        }
    }

    /// The messages shown before the newest load's first message, when they join up with it. Empty when the newest
    /// load does not reach the messages shown (a gap would otherwise be hidden).
    private func keptAbove(_ newest: [ChatMessage]) -> [ChatMessage] {
        guard let first = newest.first, let at = messages.firstIndex(where: { $0.id == first.id }) else { return [] }
        let newestIds = Set(newest.map(\.id))
        return messages[..<at].filter { !newestIds.contains($0.id) }
    }

    /// After a load or a message that failed: loads again after a while, at the pace a broken reply is tried again, and
    /// then keeps to the longest wait. Not in the background: coming back loads anyway.
    private func tryAgainLater() {
        guard !away, !disconnected else { return }
        let waits = BackendTransport.retryDelays
        let wait = waits[min(failedLoads, waits.count - 1)]
        failedLoads += 1
        nextTry?.cancel()
        nextTry = Task { [weak self, pause] in
            try? await pause(wait)
            guard !Task.isCancelled else { return }
            // A task of its own: the next wait, or going away, cancels this one, and its requests with it.
            Task { await self?.reload() }
        }
    }

    // MARK: Live

    /// Keeps the backend's live stream open while the app is in front (MAR-160, ADR-026 point 8). Each change it tells
    /// loads the conversation, as coming back does, so what was said on another of the member's phones shows here,
    /// and an answer still being written there is followed as it arrives. A stream that ends is opened again after a
    /// wait, at the pace a load is tried again; on opening the backend tells its newest number, so what was said
    /// meanwhile is loaded then. Not in the background, and not once disconnected. A transport without a live stream
    /// opens nothing.
    private func watch() {
        guard watching == nil, !away, !disconnected else { return }
        watching = Task { [weak self] in
            var drops = 0
            while let changes = self?.openTheLiveStream() {
                do {
                    for try await _ in changes {
                        drops = 0
                        // A task of its own: a load can follow a running answer for long, and this goes on listening.
                        Task { await self?.reload() }
                    }
                } catch TransportError.signedOut {
                    self?.signedOut = true
                    return
                } catch {
                    // Out of reach or broken: opened again after the wait below.
                }
                let waits = BackendTransport.retryDelays
                guard !Task.isCancelled, let pause = self?.pause else { return }
                try? await pause(waits[min(drops, waits.count - 1)])
                drops += 1
            }
        }
    }

    /// The live stream, opened now. Nil when it is not to be open: let go of, in the background, disconnected, or a
    /// transport without one.
    private func openTheLiveStream() -> AsyncThrowingStream<Int, Error>? {
        guard !Task.isCancelled, !away, !disconnected else { return nil }
        return transport.liveChanges()
    }

    /// Closes the live stream: the backend sees the connection end.
    private func stopWatching() {
        watching?.cancel()
        watching = nil
    }
}
