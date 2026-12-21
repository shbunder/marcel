import Foundation
import MarcelCore

/// What the app starts with: how it pairs, what answers in the conversation, and where unsent messages are kept.
/// The development switches below are compiled out of release builds.
struct AppStart {
    var pairing: Pairing
    /// The conversation's transport for the backend this phone is paired with.
    var transport: (PairedBackend) -> any ChatTransport
    /// The connection screens' requests for the backend this phone is paired with.
    var connections: (PairedBackend) -> any ConnectionsClient
    /// Changes the member's own assistant at the backend this phone is paired with.
    var assistant: (PairedBackend) -> any AssistantClient
    /// The side chats list for the backend this phone is paired with (ADR-017, ADR-025).
    var sideChats: (PairedBackend) -> any SideChatsClient = { _ in MemorySideChats() }
    /// The conversation of one side chat, for the backend this phone is paired with.
    var sideTransport: (PairedBackend, String) -> any ChatTransport = { _, _ in CannedTransport() }
    var unsent: any UnsentStore
    /// The unsent messages of each side chat, kept on the phone (ADR-025).
    var sideUnsent: any SideUnsentStores = MemorySideUnsentStores()
    /// Face ID (or the passcode) before the app opens. Off only in the demo, where nobody is there to unlock it.
    var locks = true
    /// A message the app sends by itself once the conversation has loaded.
    var firstMessage: String?
    /// A pairing link the welcome screen uses by itself, as if it had been pasted.
    var pairingLink: String?
    /// Opens the sheet behind the avatar at once.
    var showsSheet = false
    /// Starts with "Create your Marcel", as after pairing.
    var creates = false
    /// Where this phone's push address goes (PUSH-1). Nil where no real backend is: the demo.
    var push: ((PairedBackend) -> BackendPush)?

    /// A normal launch: pairing and the conversation go to the real backend.
    static var normal: AppStart {
        let pairing = Pairing(service: BackendPairingService())
        return AppStart(
            pairing: pairing,
            transport: { pairing.transport(for: $0, phone: ThePhone()) },
            connections: { pairing.connections(for: $0) },
            assistant: { pairing.assistant(for: $0) },
            sideChats: { pairing.sideChats(for: $0) },
            sideTransport: { backend, id in pairing.transport(for: backend, phone: ThePhone()).sideChat(id) },
            unsent: UserDefaultsUnsentStore(),
            sideUnsent: UserDefaultsSideUnsentStores(),
            push: { pairing.push(for: $0) })
    }

    static var current: AppStart {
        #if DEBUG
        return development(ProcessInfo.processInfo.arguments)
        #else
        return normal
        #endif
    }
}

#if DEBUG
extension AppStart {
    /// `make run-demo` passes this: stand-ins only, nothing stored, no backend needed.
    static let demoArgument = "-MarcelDemo"
    /// `-MarcelPairingLink <link>`: pair with this link at the welcome screen, as if it had been pasted. Real pairing,
    /// real Keychain: for pointing the app at a backend on the laptop.
    static let pairingLinkArgument = "-MarcelPairingLink"
    /// `-MarcelSay <text>`: send this message once the conversation has loaded.
    static let sayArgument = "-MarcelSay"
    /// `-MarcelShowSheet`: open the sheet behind the avatar at once.
    static let sheetArgument = "-MarcelShowSheet"
    /// `-MarcelCreate`: start with "Create your Marcel". For the demo: on a real backend it changes the member's own.
    static let createArgument = "-MarcelCreate"
    /// `-MarcelNoLock`: no Face ID or passcode, for a simulator nobody can type a passcode into.
    static let noLockArgument = "-MarcelNoLock"

    /// Read from the launch arguments only, never from a stored setting, and compiled out of release builds: a normal
    /// launch cannot turn any of this on.
    static func development(_ arguments: [String]) -> AppStart {
        func value(after flag: String) -> String? {
            guard let at = arguments.firstIndex(of: flag), arguments.indices.contains(at + 1) else { return nil }
            return arguments[at + 1]
        }
        var start = arguments.contains(demoArgument) ? demo : normal
        start.pairingLink = value(after: pairingLinkArgument)
        start.firstMessage = value(after: sayArgument) ?? start.firstMessage
        start.showsSheet = arguments.contains(sheetArgument)
        start.creates = arguments.contains(createArgument)
        if arguments.contains(noLockArgument) { start.locks = false }
        return start
    }

    /// For development and screenshots: already paired, not locked, a short conversation with one tool step, and one
    /// message sent by itself. Everything is kept in memory, so nothing of the demo is there at the next launch.
    static var demo: AppStart {
        let backend = PairedBackend(address: URL(string: "https://demo.invalid")!,
                                    pairedAt: Date(timeIntervalSinceNow: -86_400 * 3))
        let asked = Date(timeIntervalSinceNow: -600)
        let history = [
            ChatMessage(id: "demo-1", author: .member, text: "What is the weather like in Ghent?", time: asked),
            ChatMessage(id: "demo-2", author: .marcel, text: "Sunny and 12 degrees in Ghent this afternoon.",
                        time: asked, work: Work(steps: ["weather"], started: asked, finished: asked + 6)),
        ]
        return AppStart(
            pairing: Pairing(service: BackendPairingService(), tokens: DemoTokens(), backends: DemoBackends(backend)),
            transport: { _ in CannedTransport(history: history) },
            connections: { _ in DemoConnections() },
            assistant: { _ in DemoAssistant() },
            sideChats: { _ in MemorySideChats() },
            unsent: MemoryUnsentStore(),
            locks: false,
            firstMessage: "What can you do?")
    }
}

/// The demo's connections: the kit's example service as it answers, kept in memory. Signing in to the vault works
/// with any values; nothing is sent or kept.
private actor DemoConnections: ConnectionsClient {
    private var list: [Connection] = {
        let answer = #"""
            {"connections": [
              {"id": "media", "name": "Media", "description": "Films and series: look one up, ask for one",
               "icon": "film", "state": "on",
               "reads": [{"tool": "media_search", "summary": "I look up which films and series are here or on their way"}],
               "writes": [{"tool": "media_request", "summary": "I ask for a film or series to be added for the family"}],
               "signIn": {"kind": "none"}},
              {"id": "vault", "name": "Vault",
               "description": "A pretend outside vault, for trying sign-ins: one test password opens it",
               "icon": "lock", "state": "off",
               "reads": [{"tool": "vault_list", "summary": "I look at what is in your vault"}],
               "writes": [{"tool": "vault_add", "summary": "I put an item in your vault"}],
               "signIn": {"kind": "form", "fields": [
                 {"name": "username", "label": "Username", "help": "The name you use at the vault",
                  "example": "name@vault.example", "secret": false, "per": "member"},
                 {"name": "password", "label": "App password",
                  "help": "Not your own password: an app password made for Marcel",
                  "link": "https://vault.example/app-passwords", "secret": true, "per": "member"}]}},
              {"id": "admin", "name": "Admin", "description": "Looking after this service: what it holds",
               "icon": "gearshape", "state": "owner-only", "signIn": {"kind": "none"}}
            ]}
            """#
        return (try? Connection.list(from: Data(answer.utf8))) ?? []
    }()

    func connections() async throws -> [Connection] { list }

    func signIn(_ id: String, values: [String: String]) async throws -> Connection {
        try change(id, to: .on)
    }

    func switchOff(_ id: String, forget: Bool) async throws -> Connection {
        try change(id, to: .off)
    }

    private func change(_ id: String, to state: Connection.State) throws -> Connection {
        guard let at = list.firstIndex(where: { $0.id == id }) else { throw ConnectionsError.error("No such connection.") }
        list[at].state = state
        return list[at]
    }
}

/// The demo's assistant, kept in memory.
private actor DemoAssistant: AssistantClient {
    private var now = Assistant.marcel

    func change(_ change: AssistantChange) async throws -> Assistant {
        now = Assistant(name: change.name ?? now.name, tone: change.tone ?? now.tone, avatar: change.avatar ?? now.avatar)
        return now
    }
}

private struct DemoTokens: TokenStore {
    func token() throws -> String? { "demo-token" }
    func save(_ token: String) throws {}
    func delete() throws {}
}

private struct DemoBackends: PairedBackendStore {
    let backend: PairedBackend
    init(_ backend: PairedBackend) { self.backend = backend }
    func load() -> PairedBackend? { backend }
    func save(_ backend: PairedBackend) throws {}
    func clear() {}
}
#endif
