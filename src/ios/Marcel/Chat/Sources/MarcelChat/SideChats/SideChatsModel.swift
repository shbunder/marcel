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

    @ObservationIgnored private let client: any SideChatsClient
    @ObservationIgnored private let makeChat: (SideChat) -> ChatModel
    @ObservationIgnored private var open: [String: ChatModel] = [:]

    /// `makeChat` makes the conversation of one side chat, with its own transport to the backend.
    public init(client: any SideChatsClient, makeChat: @escaping (SideChat) -> ChatModel) {
        self.client = client
        self.makeChat = makeChat
    }

    /// Loads the list. A failure keeps the list as it was and says why.
    public func reload() async {
        do {
            chats = try await client.list()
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

    /// The conversation of one side chat, the same one every time it is asked for.
    public func chat(_ side: SideChat) -> ChatModel {
        if let model = open[side.id] { return model }
        let model = makeChat(side)
        open[side.id] = model
        return model
    }

    /// The phone is disconnected: the open side chats forget what they kept unsent (`forgetUnsent`), as the conversation does.
    func forget() {
        for model in open.values { model.forgetUnsent() }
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

