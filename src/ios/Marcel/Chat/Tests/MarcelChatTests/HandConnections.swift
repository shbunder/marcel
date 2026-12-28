import Foundation
import MarcelCore

/// A connections client the test drives: it answers as told and remembers every request.
final class HandConnections: ConnectionsClient, @unchecked Sendable {
    enum Asked: Equatable {
        case list
        case signIn(String, [String: String])
        case switchOff(String, forget: Bool)
        case change(String, list: String, EntryChange)
    }

    private let lock = NSLock()
    private var log: [Asked] = []
    private var listAnswer: Result<[Connection], ConnectionsError> = .success([])
    private var changeAnswer: Result<Connection, ConnectionsError>?

    var asked: [Asked] { lock.withLock { log } }

    func listIs(_ connections: [Connection]) { lock.withLock { listAnswer = .success(connections) } }
    func listFails(_ error: ConnectionsError) { lock.withLock { listAnswer = .failure(error) } }
    /// What the next sign-in, switch-off or list change answers. Without it, the connection comes back as it was sent.
    func changeAnswers(_ answer: Result<Connection, ConnectionsError>) { lock.withLock { changeAnswer = answer } }

    /// Happens after the list was asked and before its answer arrives.
    var whileListing: (@Sendable () async -> Void)?

    func connections() async throws -> [Connection] {
        await whileListing?()
        return try lock.withLock {
            log.append(.list)
            return try listAnswer.get()
        }
    }

    func signIn(_ id: String, values: [String: String]) async throws -> Connection {
        try lock.withLock {
            log.append(.signIn(id, values))
            return try (changeAnswer ?? .failure(.unexpected(0))).get()
        }
    }

    func switchOff(_ id: String, forget: Bool) async throws -> Connection {
        try lock.withLock {
            log.append(.switchOff(id, forget: forget))
            return try (changeAnswer ?? .failure(.unexpected(0))).get()
        }
    }

    func change(_ id: String, list: String, _ change: EntryChange) async throws -> Connection {
        try lock.withLock {
            log.append(.change(id, list: list, change))
            return try (changeAnswer ?? .failure(.unexpected(0))).get()
        }
    }
}

/// Connections as a service would describe them, for the tests.
enum Sample {
    static let username = Connection.Field(name: "username", label: "Username", help: "The name you use at the vault",
                                           example: "name@vault.example")
    static let password = Connection.Field(name: "password", label: "App password",
                                           help: "Not your own password: an app password made for Marcel",
                                           link: URL(string: "https://vault.example/app-passwords"), secret: true)
    static let server = Connection.Field(name: "server", label: "Server address", help: "", per: .family)
    static let key = Connection.Field(name: "key", label: "Family key", help: "", secret: true, per: .family)

    static func make(_ id: String, _ state: Connection.State, kind: Connection.SignIn.Kind = .form,
                     fields: [Connection.Field] = [username, password], icon: String? = nil,
                     stopped: Connection.Stop? = nil, reads: [Connection.Tool] = [],
                     writes: [Connection.Tool] = []) -> Connection {
        Connection(id: id, name: id.capitalized, description: "About \(id)", audience: "adults", icon: icon,
                   state: state, stopped: stopped, reads: reads, writes: writes,
                   signIn: Connection.SignIn(kind: kind, fields: kind == .form ? fields : []))
    }

    /// The calendar list of an ICS connection, as the kit answers it (MarcelCore's Fixtures/calendars.json).
    static func calendarList(_ entries: [Connection.EntryList.Entry], secret: Bool = false) -> Connection.EntryList {
        Connection.EntryList(id: "calendars", label: "Calendars", help: "Calendars you subscribe to with a link",
                             value: .init(label: "Link", help: "The .ics or webcal address of the calendar",
                                          secret: secret),
                             entries: entries)
    }

    static let work = Connection.EntryList.Entry(id: "9444274c2376", name: "Work",
                                                 value: "https://calendar.example/work.ics")
    static let club = Connection.EntryList.Entry(id: "0d3b9a2fb237", name: "Club",
                                                 value: "webcal://club.example/matches.ics")

    static func calendars(_ entries: [Connection.EntryList.Entry] = [work, club], secret: Bool = false) -> Connection {
        Connection(id: "ics_calendar", name: "Calendars", description: "Calendars you subscribe to with a link",
                   audience: "everyone", icon: "calendar", state: entries.isEmpty ? .off : .on,
                   reads: [.init(tool: "ics_calendar_events", summary: "I read the calendars you subscribe to")],
                   signIn: .init(kind: .none), lists: [calendarList(entries, secret: secret)])
    }

    static let vault = make("vault", .off, icon: "lock",
                            reads: [.init(tool: "vault_list", summary: "I look at what is in your vault")],
                            writes: [.init(tool: "vault_add", summary: "I put an item in your vault")])
}
