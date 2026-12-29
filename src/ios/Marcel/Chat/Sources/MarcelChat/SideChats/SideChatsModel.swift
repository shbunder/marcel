import AvatarKit
import MarcelCore
import Observation

/// The member's side chats (ADR-017, ADR-025): the list under the bar, starting one, and each side chat's conversation.
///
/// Each side chat has its own `ChatModel`, made once and kept while the app runs, so going back to the list and opening
/// a side chat again finds it as it was left. Nothing said in one reaches the main conversation: they share no state.
@MainActor
@Observable
public final class SideChatsModel {
    /// The list, the one changed last first, as the backend gives it. Empty until the first load.
    public private(set) var chats: [SideChat] = []
    /// What the list says when it could not be loaded or a chat could not be started; nil when all is well.
    public private(set) var problem: String?
    /// The name the member gave their assistant, for the sentences that name it.
    public var assistantName = Assistant.marcel.name

    /// Where an answer sent to the conversation stands: being sent, sent, or failed with the reason.
    public enum NoteSend: Equatable, Sendable {
        case sending
        case sent
        case failed(String)
    }

    /// The side chat just deleted, while "Undo" can still bring it back. Gone from `chats` until it is committed.
    public private(set) var pendingDeletion: SideChat?
    /// Where the pending side chat stood in the list, so "Undo" puts it back there.
    @ObservationIgnored private var pendingIndex = 0
    /// How each answer sent to the conversation stands, by its side chat and its words: a side chat loaded again (after a
    /// broken connection) gives its rows other ids, and the backend knows a sent answer by its words too.
    private var sendStates: [String: NoteSend] = [:]
    /// Told when an answer is in the main conversation, so that it loads again and shows the note.
    public var answerSent: () -> Void = {}

    @ObservationIgnored private let client: any SideChatsClient
    @ObservationIgnored private let makeChat: (SideChat) -> ChatModel
    @ObservationIgnored private var open: [String: ChatModel] = [:]
    /// How long "Undo" is offered before the deletion is sent to the backend.
    @ObservationIgnored private let undoWindow: Duration
    @ObservationIgnored private let pause: @Sendable (Duration) async throws -> Void

    /// `makeChat` makes the conversation of one side chat, with its own transport to the backend. `pause` waits out the
    /// "Undo" window; it is the same wait the conversation uses between tries.
    public init(client: any SideChatsClient, undoWindow: Duration = .seconds(5),
                pause: @escaping @Sendable (Duration) async throws -> Void = { try await Task.sleep(for: $0) },
                makeChat: @escaping (SideChat) -> ChatModel) {
        self.client = client
        self.makeChat = makeChat
        self.undoWindow = undoWindow
        self.pause = pause
    }

    /// Deletes a side chat: it leaves the list now, and "Undo" can bring it back whole until the window ends. Then
    /// the backend is asked. Another deletion asked meanwhile sends the one before it at once.
    public func delete(_ chat: SideChat) async {
        await commitDeletion()
        guard let at = chats.firstIndex(where: { $0.id == chat.id }) else { return }
        pendingIndex = at
        pendingDeletion = chats.remove(at: at)
        problem = nil
        let window = undoWindow
        let pause = pause
        Task { [weak self] in
            try? await pause(window)
            await self?.commitDeletion()
        }
    }

    /// Brings the pending side chat back where it was, whole: its conversation was never let go of.
    public func undoDelete() {
        guard let chat = pendingDeletion else { return }
        chats.insert(chat, at: min(pendingIndex, chats.count))
        pendingDeletion = nil
    }

    /// Sends the pending deletion to the backend now. A refused one puts the chat back and says why.
    public func commitDeletion() async {
        guard let chat = pendingDeletion else { return }
        pendingDeletion = nil
        do {
            try await client.delete(chat.id)
            open[chat.id] = nil
        } catch {
            chats.insert(chat, at: min(pendingIndex, chats.count))
            problem = sentence(error)
        }
    }

    /// The app goes to the background: a deletion still waiting for Undo is made final, so a restart finds it as the
    /// member left it.
    public func wentAway() async {
        await commitDeletion()
    }

    /// Sends an answer of a side chat to the main conversation, once. Before it is sent again (after a lost reply, or
    /// "Try again") the main conversation is asked whether it already came, so it is never there twice.
    public func sendAnswer(_ row: ChatMessage, from chat: SideChat) async {
        let key = Self.key(row, chat)
        if sendStates[key] == .sending || sendStates[key] == .sent { return }
        sendStates[key] = .sending
        do {
            let there = try await client.sentToConversation(from: chat.id)
            if !there.contains(row.text) {
                try await client.sendToConversation(row.text, from: chat.id)
            }
            sendStates[key] = .sent
            answerSent()
        } catch {
            sendStates[key] = .failed(sentence(error))
        }
    }

    /// Where sending this answer of the side chat to the conversation stands; nil when it was not asked.
    public func sendState(of row: ChatMessage, in chat: SideChat) -> NoteSend? {
        sendStates[Self.key(row, chat)]
    }

    private static func key(_ row: ChatMessage, _ chat: SideChat) -> String { chat.id + "\n" + row.text }

    /// Loads the list. A failure keeps the list as it was and says why.
    public func reload() async {
        do {
            // A chat waiting for "Undo" is not the backend's to show until its deletion is sent (SIDE-1b).
            chats = try await client.list().filter { $0.id != pendingDeletion?.id }
            problem = nil
        } catch {
            problem = sentence(error)
        }
    }

    /// Starts a new side chat, first in the list, and gives it back. Nil when the backend did not start it.
    public func start() async -> SideChat? {
        do {
            let chat = try await client.start()
            chats.insert(chat, at: 0)
            problem = nil
            return chat
        } catch {
            problem = sentence(error)
            return nil
        }
    }

    /// The side chat a note in the conversation names, as the backend has it now: nil when it was deleted (the note
    /// then opens nothing). Asks the backend, so a chat deleted on another phone is not opened either.
    public func sideChat(withId id: String) async -> SideChat? {
        await reload()
        return chats.first { $0.id == id }
    }

    /// The conversation of one side chat, the same one every time it is asked for. Each answer in it loads the list
    /// again: the backend names a new side chat after its first message, and its header shows that name (MAR-346).
    public func chat(_ side: SideChat) -> ChatModel {
        if let model = open[side.id] { return model }
        let model = makeChat(side)
        model.answeredAMessage = { [weak self] in Task { await self?.reload() } }
        open[side.id] = model
        return model
    }

    /// The side chat as the list knows it now: with the title the backend gave it since it was opened. As it was
    /// opened when the list no longer has it.
    public func current(_ side: SideChat) -> SideChat {
        chats.first { $0.id == side.id } ?? side
    }

    /// The phone is disconnected: the open side chats forget what they kept unsent (`forgetEverything`), as the conversation does.
    func forget() {
        for model in open.values { model.forgetEverything() }
    }

    /// The app is in front again: the side chats that are open catch up, as the main conversation does.
    public func cameBack() async {
        for model in open.values { await model.cameBack() }
    }

    private func sentence(_ error: Error) -> String {
        (error as? TransportError)?.sentence(assistant: assistantName)
            ?? TransportError.unreachable.sentence(assistant: assistantName)
    }
}

