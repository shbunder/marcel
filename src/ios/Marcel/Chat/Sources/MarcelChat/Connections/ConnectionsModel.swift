import Foundation
import MarcelCore
import Observation

/// The member's connections, as the Connections screens show them (experience.md, "Building the connection screens
/// (KIT-4b)"). Everything is drawn from the `GET /connections` answer: the app has no code for any one connection,
/// so a connection added on the home server shows up without an app update.
///
/// This model is the one place the connections are kept while the screens are open. A sign-in or a switch-off puts
/// the answer's connection in place of the old one, so every screen shows it as the answer now has it.
@MainActor
@Observable
public final class ConnectionsModel {
    public enum Phase: Equatable, Sendable {
        /// Before the first answer: the title and a small spinner.
        case loading
        case loaded
        /// The list could not be loaded; the sentence goes in the amber box, with "Try again".
        case failed(String)
    }

    public private(set) var phase: Phase = .loading
    public private(set) var connections: [Connection] = []
    /// The backend no longer knows this phone. The app goes back to the welcome screen.
    public private(set) var signedOut = false
    /// Why the last switch-off did not go through; nil when it did.
    public private(set) var switchOffProblem: String?
    /// The connection being switched off, while the request runs.
    public private(set) var switchingOff: String?
    /// The member's assistant (ADR-018), for the sentences that speak of it.
    public var assistantName: String

    @ObservationIgnored let client: any ConnectionsClient
    @ObservationIgnored let calendar: Calendar
    /// The member's kept sites (MAR-359), shown on the page of a connection that says `sites`. Nil without a client.
    public let sites: SitesModel?

    public init(client: any ConnectionsClient, sites: (any SitesClient)? = nil,
                assistantName: String = Assistant.marcel.name, calendar: Calendar = .current) {
        self.client = client
        self.assistantName = assistantName
        self.calendar = calendar
        self.sites = sites.map { SitesModel(client: $0, calendar: calendar) }
        self.sites?.connections = self
    }

    public var title: String { String(localized: "Connections", bundle: .module) }

    public var subtitle: String {
        assistantName == Assistant.marcel.name
            ? String(localized: "Only your Marcel uses your sign-ins.", bundle: .module)
            : String(localized: "Only \(assistantName) uses your sign-ins.", bundle: .module)
    }

    public var emptySentence: String {
        String(localized: "No connections yet. The person who runs Marcel at home adds them.", bundle: .module)
    }

    /// Loads the list. A list already shown stays until the new answer replaces it.
    public func load() async {
        do {
            connections = try await client.connections()
            phase = .loaded
        } catch ConnectionsError.signedOut {
            signedOut = true
        } catch {
            connections = []
            phase = .failed(Self.sentence(error))
        }
    }

    public func connection(_ id: String) -> Connection? {
        connections.first { $0.id == id }
    }

    /// Puts a connection as an answer now has it in place of the one shown.
    func replace(_ connection: Connection) {
        if let at = connections.firstIndex(where: { $0.id == connection.id }) {
            connections[at] = connection
        } else {
            connections.append(connection)
        }
    }

    func signOut() { signedOut = true }

    static func sentence(_ error: Error) -> String {
        (error as? ConnectionsError ?? .unexpected(0)).sentence
    }

    // MARK: The list

    /// How many connections need signing in again.
    public var needsYou: Int { connections.filter { $0.state == .stopped && $0.isUnderstood }.count }

    /// At most three groups (MAR-210): Needs you, On, Available, each only when it has a connection, rows in the
    /// answer's order. What is not for this member (only for the owner, not for children) is not shown at all.
    /// Connections this version does not understand come last under Available, greyed: their page says to update.
    public var groups: [ConnectionGroup] {
        let shown = connections.filter { Self.group(of: $0) != nil }
        let order: [(Group, String)] = [
            (.needsYou, String(localized: "Needs you", bundle: .module)), (.on, String(localized: "On", bundle: .module)),
            (.available, String(localized: "Available", bundle: .module)),
        ]
        return order.compactMap { group, label in
            let inGroup = shown.filter { Self.group(of: $0) == group }
            let rows = (inGroup.filter(\.isUnderstood) + inGroup.filter { !$0.isUnderstood }).map { row($0) }
            return rows.isEmpty ? nil : ConnectionGroup(label: label, isNeedsYou: group == .needsYou, rows: rows)
        }
    }

    private enum Group { case needsYou, on, available }

    /// Which group a connection is listed under; nil when it is not for this member.
    private static func group(of connection: Connection) -> Group? {
        switch connection.state {
        case .ownerOnly, .notForChildren: nil
        case _ where !connection.isUnderstood: .available
        case .stopped: .needsYou
        case .on: .on
        default: .available
        }
    }

    private func row(_ connection: Connection) -> ConnectionRow {
        let second: String
        let trailing: ConnectionRow.Trailing
        switch connection.state {
        case _ where !connection.isUnderstood:
            (second, trailing) = (connection.description, .chevron)
        case .stopped:
            (second, trailing) = (ConnectionPage.stoppedOn(connection, calendar), .signIn)
        case .on where connection.signIn.kind == .none && !connection.lists.isEmpty:
            let names = connection.lists.flatMap(\.entries).map(\.name)
            (second, trailing) = (ConnectionPage.joined(names), .chevron)
        case .on where connection.signIn.kind == .none:
            (second, trailing) = (String(localized: "No sign-in needed", bundle: .module), .chevron)
        case .waitingForOwner:
            (second, trailing) = (String(localized: "The owner sets it up for the family first", bundle: .module), .chevron)
        default:
            (second, trailing) = (connection.description, .chevron)
        }
        return ConnectionRow(connection: connection, secondLine: second, trailing: trailing,
                             isDimmed: !connection.isUnderstood)
    }

    // MARK: One connection

    public func page(_ id: String) -> ConnectionPage? {
        connection(id).map { ConnectionPage($0, assistant: assistantName, calendar: calendar) }
    }

    /// The kept sites, on the page of a connection that says `sites` and is open to the member.
    public func sitesShown(_ id: String) -> SitesModel? {
        guard let connection = connection(id), connection.sites, connection.isUnderstood,
              ![.ownerOnly, .notForChildren, .waitingForOwner].contains(connection.state) else { return nil }
        return sites
    }

    public func switchOffSheet(_ id: String) -> SwitchOffSheet? {
        connection(id).map { SwitchOffSheet($0, assistant: assistantName) }
    }

    /// A fresh form for signing in to this connection, with empty fields.
    public func form(_ id: String) -> SignInForm? {
        connection(id).map { SignInForm(connection: $0, model: self) }
    }

    /// One of a connection's lists, as its screen shows it.
    public func listPage(_ id: String, list: String) -> EntryListPage? {
        entryList(id, list).map(EntryListPage.init)
    }

    /// A fresh screen for adding an entry to a list (`entry` nil), or for renaming or removing one.
    public func editor(_ id: String, list: String, entry: String? = nil) -> EntryEditor? {
        guard let found = entryList(id, list) else { return nil }
        let chosen = entry.flatMap { e in found.entries.first { $0.id == e } }
        if entry != nil, chosen == nil { return nil }
        return EntryEditor(connectionID: id, list: found, entry: chosen, model: self)
    }

    private func entryList(_ id: String, _ list: String) -> Connection.EntryList? {
        connection(id)?.lists.first { $0.id == list }
    }

    /// Switches a connection off, and forgets what was learned from it when asked. True when it went through; the
    /// connection then shows as the answer has it.
    @discardableResult
    public func switchOff(_ id: String, forget: Bool) async -> Bool {
        switchingOff = id
        switchOffProblem = nil
        defer { switchingOff = nil }
        do {
            replace(try await client.switchOff(id, forget: forget))
            return true
        } catch ConnectionsError.signedOut {
            signedOut = true
        } catch {
            switchOffProblem = Self.sentence(error)
        }
        return false
    }

    public func clearSwitchOffProblem() { switchOffProblem = nil }
}

/// One group of the list: a small grey label in the pixel font, and its rows in one rounded card.
public struct ConnectionGroup: Equatable, Identifiable, Sendable {
    public var label: String
    /// "Needs you" has a small amber square before its label.
    public var isNeedsYou: Bool
    public var rows: [ConnectionRow]

    public var id: String { label }
}

/// One row: the icon, the name in semibold, a grey second line, and what is on the right.
public struct ConnectionRow: Equatable, Identifiable, Sendable {
    public enum Trailing: Equatable, Sendable {
        /// A small "Sign in" button, for a stopped connection.
        case signIn
        case chevron
    }

    public var connection: Connection
    public var secondLine: String
    public var trailing: Trailing
    /// Shown at 60% strength.
    public var isDimmed: Bool

    public var id: String { connection.id }
    public var name: String { connection.name }

    /// The plain plug sign, for a connection without an icon or with one this phone does not have.
    public static let plug = "powerplug"

    /// The SF Symbol to show for an `icon`; `exists` says whether the phone has a symbol of that name.
    public static func symbol(for icon: String?, exists: (String) -> Bool) -> String {
        guard let icon, !icon.isEmpty, exists(icon) else { return plug }
        return icon
    }
}
