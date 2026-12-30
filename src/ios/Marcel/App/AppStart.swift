import Foundation
import MarcelCore
import WidgetKit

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
    /// Tells the backend this phone was paired with that it disconnected (MAR-261).
    var disconnecting: (PairedBackend) -> any DisconnectTelling = { BackendDisconnect(address: $0.address) }
    /// The member's memory at the backend this phone is paired with (MAR-240).
    var memory: (PairedBackend) -> any MemoryClient = { _ in MemoryInTheApp() }
    /// Face ID (or the passcode) before the app opens. Off only in the demo, where nobody is there to unlock it.
    var locks = true
    /// A message the app sends by itself once the conversation has loaded.
    var firstMessage: String?
    /// A pairing link the welcome screen uses by itself, as if it had been pasted.
    var pairingLink: String?
    /// Opens "Your Marcel" at once.
    var showsYourMarcel = false
    /// Starts with "Create your Marcel", as after pairing.
    var creates = false
    /// Where this phone's push address goes (PUSH-1). Nil where no real backend is: the demo.
    var push: ((PairedBackend) -> BackendPush)?
    /// A push address given instead of the one Apple gives, for a simulator, which gets none from Apple. Set only by a
    /// development switch.
    var pushAddress: Data?

    /// A normal launch: pairing and the conversation go to the real backend.
    static var normal: AppStart {
        // The widget reads the assistant's name and avatar from the App Group; it draws again when they change.
        let widget = UserDefaultsWidgetShelf(changed: { WidgetCenter.shared.reloadAllTimelines() })
        let pairing = Pairing(service: BackendPairingService(), widget: widget)
        pairing.shareWithWidget()
        return AppStart(
            pairing: pairing,
            transport: {
                KeepingTransport(pairing.transport(for: $0, phone: ThePhone()), copy: ConversationCopyFile(paired: $0))
            },
            connections: { pairing.connections(for: $0) },
            assistant: { pairing.assistant(for: $0) },
            sideChats: { pairing.sideChats(for: $0) },
            sideTransport: { backend, id in pairing.transport(for: backend, phone: ThePhone()).sideChat(id) },
            unsent: UserDefaultsUnsentStore(),
            sideUnsent: UserDefaultsSideUnsentStores(),
            memory: { pairing.memory(for: $0) },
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
    static let demoArgument = "-MarcelDemo" // not shown: a launch argument
    /// `-MarcelPairingLink <link>`: pair with this link at the welcome screen, as if it had been pasted. Real pairing,
    /// real Keychain: for pointing the app at a backend on the laptop.
    static let pairingLinkArgument = "-MarcelPairingLink" // not shown: a launch argument
    /// `-MarcelSay <text>`: send this message once the conversation has loaded.
    static let sayArgument = "-MarcelSay" // not shown: a launch argument
    /// `-MarcelShowYourMarcel`: open "Your Marcel", the page behind the avatar, at once.
    static let yourMarcelArgument = "-MarcelShowYourMarcel" // not shown: a launch argument
    /// `-MarcelCreate`: start with "Create your Marcel". For the demo: on a real backend it changes the member's own.
    static let createArgument = "-MarcelCreate" // not shown: a launch argument
    /// `-MarcelNoLock`: no Face ID or passcode, for a simulator nobody can type a passcode into.
    static let noLockArgument = "-MarcelNoLock" // not shown: a launch argument
    /// `-MarcelPushAddress <hex>`: give the backend this push address once notifications are allowed, instead of
    /// Apple's, which a simulator does not get. To try a member's several phones against the stand-in backend (MAR-306).
    static let pushAddressArgument = "-MarcelPushAddress" // not shown: a launch argument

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
        start.showsYourMarcel = arguments.contains(yourMarcelArgument)
        start.creates = arguments.contains(createArgument)
        if arguments.contains(noLockArgument) { start.locks = false }
        start.pushAddress = value(after: pushAddressArgument).flatMap(hexBytes)
        return start
    }

    /// The bytes a push address in hex stands for, as iOS gives them; nil for text that is not an even number of hex digits.
    static func hexBytes(_ hex: String) -> Data? {
        guard !hex.isEmpty, hex.count.isMultiple(of: 2) else { return nil }
        var bytes = Data()
        var rest = Substring(hex)
        while !rest.isEmpty {
            guard let byte = UInt8(rest.prefix(2), radix: 16) else { return nil }
            bytes.append(byte)
            rest = rest.dropFirst(2)
        }
        return bytes
    }

    /// For development and screenshots: already paired, not locked, a short conversation with one tool step, and one
    /// message sent by itself. Everything is kept in memory, so nothing of the demo is there at the next launch.
    static var demo: AppStart {
        let backend = PairedBackend(address: URL(string: "https://demo.invalid")!,
                                    pairedAt: Date(timeIntervalSinceNow: -86_400 * 3))
        let asked = Date(timeIntervalSinceNow: -600)
        // not shown: the demo, a debug build's switch (make run-demo), here and below
        let history = [
            // not shown: the demo
            ChatMessage(id: "demo-1", author: .member, text: "What is the weather like in Ghent?", time: asked),
            // not shown: the demo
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
            disconnecting: { _ in NobodyToTell() },
            memory: { _ in demoMemory(at: asked) },
            locks: false,
            firstMessage: "What can you do?") // not shown: the demo
    }
}

/// The demo's memory: two notes, one learned in the conversation (MAR-240). Not shown to a member: a debug build's
/// switch (make run-demo).
private func demoMemory(at learned: Date) -> MemoryInTheApp {
    let weather = MemoryNote(name: "weather.md", line: "Likes to know the weather in Ghent", // not shown: the demo
                             text: "# Likes to know the weather in Ghent\n- Asks most mornings.", // not shown: the demo
                             learned: .init(messageId: "demo-2", at: learned))
    let family = MemoryNote(name: "family.md", line: "Has a sister, Ann", text: "- Has a sister, Ann.") // not shown: the demo
    let lines = [weather, family].map { MemoryLine(name: $0.name, line: $0.line) }
    return MemoryInTheApp(groups: [MemoryGroup(title: "People", notes: [lines[1]]), // not shown: the demo
                                   MemoryGroup(title: "Days", notes: [lines[0]])], // not shown: the demo
                          notes: [weather, family])
}

/// The demo has no backend to tell that it disconnected.
private struct NobodyToTell: DisconnectTelling {
    func disconnect(token: String) async -> Bool { true }
}

/// The demo's connections: the kit's example service as it answers, kept in memory. Signing in to the vault works
/// with any values; nothing is sent or kept.
private actor DemoConnections: ConnectionsClient {
    private var list: [Connection] = {
        // not shown: the demo's connections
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
              {"id": "ics_calendar", "name": "Calendars", "description": "Calendars you subscribe to with a link",
               "icon": "calendar", "state": "on",
               "reads": [{"tool": "ics_calendar_events", "summary": "I read the calendars you subscribe to"}],
               "signIn": {"kind": "none"},
               "lists": [{"id": "calendars", "label": "Calendars", "help": "Calendars you subscribe to with a link",
                 "value": {"label": "Link", "help": "The .ics or webcal address of the calendar", "secret": false},
                 "entries": [{"id": "work", "name": "Work", "value": "https://calendar.example/work.ics"},
                             {"id": "club", "name": "Club", "value": "webcal://club.example/matches.ics"}]}]},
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

    /// A list change as the kit makes it: kept in memory, on while a list has an entry.
    func change(_ id: String, list listID: String, _ change: EntryChange) async throws -> Connection {
        guard let at = list.firstIndex(where: { $0.id == id }),
              let l = list[at].lists.firstIndex(where: { $0.id == listID }) else {
            // not shown: the demo's stand-in service, in a debug build only
            throw ConnectionsError.error("No such list.")
        }
        var entries = list[at].lists[l].entries
        switch change {
        case .add(let name, let value):
            guard !entries.contains(where: { $0.name == name }) else {
                // not shown: the demo's stand-in service, in a debug build only
                throw ConnectionsError.error("\(list[at].lists[l].label) already has an entry named '\(name)'")
            }
            entries.append(.init(id: UUID().uuidString.prefix(12).lowercased(), name: name, value: value))
        case .rename(let entry, let name):
            entries = entries.map { $0.id == entry ? .init(id: $0.id, name: name, value: $0.value) : $0 }
        case .remove(let entry):
            entries.removeAll { $0.id == entry }
        }
        list[at].lists[l].entries = entries
        list[at].state = list[at].lists.contains { !$0.entries.isEmpty } ? .on : .off
        return list[at]
    }

    private func change(_ id: String, to state: Connection.State) throws -> Connection {
        // not shown: the demo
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

    func introduce() async throws {}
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
