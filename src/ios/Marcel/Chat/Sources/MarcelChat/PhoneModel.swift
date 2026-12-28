import AvatarKit
import MarcelCore
import Observation
import SwiftUI

/// Who this phone belongs to: nobody until it is paired, then one member until it is disconnected.
@MainActor
@Observable
public final class PhoneModel {
    public private(set) var member: MemberModel?
    /// The phone disconnected, but the home server could not be told (MAR-261): it may still let the old token in.
    public private(set) var serverNotTold = false
    /// The home server refused this phone's token (MAR-205): the welcome screen says so. The member's unsent messages
    /// are still kept, for them only.
    public private(set) var noLongerConnected = false

    @ObservationIgnored private let pairing: Pairing
    @ObservationIgnored private let unsent: any UnsentStore
    @ObservationIgnored private let transport: (PairedBackend) -> any ChatTransport
    @ObservationIgnored private let connections: (PairedBackend) -> any ConnectionsClient
    @ObservationIgnored private let assistant: (PairedBackend) -> any AssistantClient
    @ObservationIgnored private let disconnecting: (PairedBackend) -> any DisconnectTelling

    /// The last three make what talks to the backend this phone is paired with. `creates` starts with "Create your
    /// Marcel" on a phone that is already paired, for a screenshot.
    public init(pairing: Pairing, unsent: any UnsentStore, creates: Bool = false,
                transport: @escaping (PairedBackend) -> any ChatTransport,
                connections: @escaping (PairedBackend) -> any ConnectionsClient,
                assistant: @escaping (PairedBackend) -> any AssistantClient,
                disconnecting: @escaping (PairedBackend) -> any DisconnectTelling = {
                    BackendDisconnect(address: $0.address)
                }) {
        self.pairing = pairing
        self.unsent = unsent
        self.transport = transport
        self.connections = connections
        self.assistant = assistant
        self.disconnecting = disconnecting
        member = pairing.backend.map { member(for: $0, creates: creates) }
    }

    /// The avatar every screen shows, with its colours.
    public var avatar: AvatarLook { member?.chat.assistant.look ?? .standIn }

    /// The backend no longer knows this phone.
    public var signedOut: Bool { member?.signedOut ?? false }

    /// Pairs with what was scanned or pasted. Throws the reason it did not work.
    public func pair(_ text: String) async throws {
        let backend = try await pairing.pair(text)
        // What is still kept stays only for the member who wrote it: the same member pairing again after a refusal.
        unsent.keep(onlyOf: backend.owner)
        serverNotTold = false
        noLongerConnected = false
        member = member(for: backend, creates: CreateMarcel.isFor(backend.assistant))
    }

    /// The home server refused this phone's token (a 401): the pairing and the copy of the conversation go, and the
    /// welcome screen says why. Unlike disconnecting, the member's unsent messages stay, so that pairing again gives them
    /// back; another member pairing on this phone removes them (MAR-205).
    public func refused() {
        guard member != nil else { return }
        member?.chat.forgetEverything(keepingUnsent: true)
        pairing.forget()
        member = nil
        serverNotTold = false
        noLongerConnected = true
    }

    /// "Disconnect this phone": the phone forgets itself at once, as `forget` does, then tells the home server, which lets
    /// its token in no longer and forgets its push address (MAR-261). With the server out of reach the phone is
    /// disconnected all the same, and `serverNotTold` says so.
    public func disconnect() async {
        let tell = pairing.leave(telling: disconnecting)
        forget()
        serverNotTold = false
        noLongerConnected = false
        let told = await tell()
        // Paired again meanwhile: that pairing is not the one the server was not told of.
        if !told, member == nil { serverNotTold = true }
    }

    /// "Disconnect this phone", or the backend no longer knows it: the token, the address, the unsent
    /// messages and the copy of the conversation go.
    public func forget() {
        // First, so that a message still being sent is not kept for whoever pairs next.
        member?.chat.forgetEverything()
        pairing.forget()
        member = nil
    }

    /// The app moved to the front, the background or in between. iOS passes through `.inactive` both ways, so a return
    /// never comes straight from `.background`. The task it returns ends when the conversation is up to date.
    @discardableResult
    public func scene(_ phase: ScenePhase) -> Task<Void, Never>? {
        guard let chat = member?.chat else { return nil }
        // Closing the connection tells the backend nobody is watching, so it announces the reply (PUSH-1).
        if phase == .background { chat.wentAway() }
        return phase == .active ? Task { await chat.cameBack() } : nil
    }

    private func member(for backend: PairedBackend, creates: Bool) -> MemberModel {
        unsent.claim(for: backend.owner)
        // It starts with the assistant kept with the pairing, so its name and avatar show at once.
        let chat = ChatModel(transport: transport(backend), unsent: OwnedUnsentStore(unsent, owner: backend.owner),
                             assistant: backend.assistant,
                             remember: { [pairing] in pairing.remember($0) })
        return MemberModel(backend: backend, chat: chat, connections: ConnectionsModel(client: connections(backend)),
                           assistant: assistant(backend), creates: creates)
    }
}

/// Everything the app shows of the member this phone belongs to.
@MainActor
@Observable
public final class MemberModel {
    public let backend: PairedBackend
    public let chat: ChatModel
    public let connections: ConnectionsModel
    /// Their own assistant, to change.
    public let yours: YourMarcelModel
    /// "Create your Marcel", from pairing until it is done.
    public private(set) var create: CreateMarcel?

    init(backend: PairedBackend, chat: ChatModel, connections: ConnectionsModel, assistant: any AssistantClient,
         creates: Bool) {
        self.backend = backend
        self.chat = chat
        self.connections = connections
        let yours = YourMarcelModel(assistant: chat.assistant, client: assistant) { chat.take($0) }
        self.yours = yours
        create = creates ? CreateMarcel(model: yours) : nil
        connections.assistantName = chat.assistantName
        // The conversation hears of every change first, its own loads and what is saved here; the others from it.
        chat.assistantChanged = { [weak connections, weak yours] now in
            connections?.assistantName = now.name
            yours?.heard(now)
        }
    }

    public func created() { create = nil }

    var signedOut: Bool { chat.signedOut || connections.signedOut || yours.signedOut }
}
