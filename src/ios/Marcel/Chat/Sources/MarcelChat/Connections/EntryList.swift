import Foundation
import MarcelCore
import Observation

/// What a connection's list screen shows (Kairos `design/connection-list-screen`, KIT-12c): the member's own entries,
/// each a name and its link, and the way to add one. Drawn from the answer alone, as every connection screen is: the
/// words come from the list's own label ("Calendars", "Link").
///
/// A link is shown only on these screens, to the member whose entry it is. It is never logged, and never goes to the
/// conversation (owner, 2026-12-23).
public struct EntryListPage: Equatable, Sendable {
    /// One entry: its name, and under it the link shortened to where it points, or "Kept locked".
    public struct Row: Equatable, Sendable, Identifiable {
        public var id: String
        public var name: String
        public var detail: String
    }

    public var title: String
    public var subtitle: String
    /// "My calendars", above the card.
    public var groupLabel: String
    public var rows: [Row]
    /// Shown instead of the card when there is no entry.
    public var emptySentence: String
    /// The main button: "Add a calendar".
    public var addTitle: String

    public init(_ list: Connection.EntryList) {
        let many = list.label.lowercased()
        title = list.label
        subtitle = list.help
        groupLabel = String(localized: "My \(many)", bundle: .module)
        rows = list.entries.map { Row(id: $0.id, name: $0.name, detail: Self.shown($0, in: list)) }
        emptySentence = String(localized: "No \(many) yet. Add one with its \(list.value.label.lowercased()).",
                               bundle: .module)
        // "Add a calendar": the article and the singular are English, so the Dutch leaves the noun out ("Toevoegen").
        addTitle = String(localized: "Add \(Self.one(list.label))", bundle: .module)
    }

    /// An entry's value as the list shows it: shortened, or "Kept locked" when it never comes back.
    static func shown(_ entry: Connection.EntryList.Entry, in list: Connection.EntryList) -> String {
        guard !list.value.secret, let value = entry.value else { return String(localized: "Kept locked", bundle: .module) }
        return short(value)
    }

    /// A link without its scheme and a "www.": "calendar.example/work.ics". Anything else as it is.
    static func short(_ value: String) -> String {
        guard let url = URLComponents(string: value), url.scheme != nil, let host = url.host, !host.isEmpty else {
            return value
        }
        let bare = host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
        let path = url.percentEncodedPath == "/" ? "" : url.percentEncodedPath
        return bare + path
    }

    /// "a calendar" for "Calendars": one of a list's entries, with its article. English only: the Dutch sentences it
    /// goes into leave it out.
    static func one(_ label: String) -> String {
        let word = singular(label.lowercased())
        return ("aeiou".contains(word.first ?? "x") ? "an " : "a ") + word // not shown: in Dutch, see above
    }

    private static func singular(_ word: String) -> String {
        for (plural, one) in [("ies", "y"), ("sses", "ss"), ("shes", "sh"), ("ches", "ch"), ("xes", "x")]
            where word.hasSuffix(plural) {
            return word.dropLast(plural.count) + one
        }
        return word.hasSuffix("s") && !word.hasSuffix("ss") ? String(word.dropLast()) : word
    }
}

/// Adding an entry to a list, or renaming or removing one (`design/connection-list-screen`, screens 2 and 3).
///
/// What the member types is kept only here, only while the screen is open. A link is sent once, in the request, and
/// kept nowhere on the phone.
@MainActor
@Observable
public final class EntryEditor {
    public enum Phase: Equatable, Sendable {
        case editing
        case sending
        /// The service did not take it: the amber box says why.
        case failed
        /// It went through; the screen goes back to the list.
        case done
    }

    public let connectionID: String
    public let list: Connection.EntryList
    /// The entry being renamed or removed; nil when adding one.
    public let entry: Connection.EntryList.Entry?
    public var name: String
    /// The link typed when adding. Not used for an entry that exists: its link cannot be changed.
    public var value = ""
    public private(set) var phase: Phase = .editing
    /// The amber box: the service's reason.
    public private(set) var warning: String?

    @ObservationIgnored private weak var model: ConnectionsModel?
    @ObservationIgnored private let assistant: String

    init(connectionID: String, list: Connection.EntryList, entry: Connection.EntryList.Entry?, model: ConnectionsModel) {
        self.connectionID = connectionID
        self.list = list
        self.entry = entry
        self.name = entry?.name ?? ""
        self.model = model
        self.assistant = model.assistantName
    }

    public var isAdding: Bool { entry == nil }
    /// The entry's name, or "Add a calendar".
    public var title: String { entry?.name ?? String(localized: "Add \(EntryListPage.one(list.label))", bundle: .module) }
    public var nameLabel: String { String(localized: "Name", bundle: .module) }
    public var nameExample: String { String(localized: "Work", bundle: .module) }
    public var valueLabel: String { list.value.label }
    public var valueHelp: String { list.value.help }
    public var valueExample: String? { list.value.example }
    /// An entry's link, as it is shown on its own screen: whole, or "Kept locked".
    public var valueShown: String {
        guard let entry else { return "" }
        guard !list.value.secret, let value = entry.value else { return String(localized: "Kept locked", bundle: .module) }
        return value
    }
    public var valueNote: String {
        String(localized: "To change the \(list.value.label.lowercased()), remove it and add it again.", bundle: .module)
    }

    public var buttonTitle: String {
        isAdding ? String(localized: "Add", bundle: .module) : String(localized: "Save the name", bundle: .module)
    }
    /// "Remove this calendar": in Dutch without the English noun ("Verwijderen").
    public var removeTitle: String { String(localized: "Remove this \(Self.word(list.label))", bundle: .module) }
    public var removeQuestion: String {
        String(localized: "Remove \(entry?.name ?? "")? \(assistant) stops reading it.", bundle: .module)
    }

    public var isSending: Bool { phase == .sending }
    /// The removal is on its way, not a name.
    public private(set) var isRemoving = false

    private var typedName: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var typedValue: String { value.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// A name, a link when adding, a new name when renaming, and nothing on its way.
    public var canSend: Bool {
        guard !isSending, !typedName.isEmpty else { return false }
        if let entry { return typedName != entry.name }
        return !typedValue.isEmpty
    }

    /// Adds the entry, or saves its new name.
    public func send() async {
        guard canSend else { return }
        if let entry {
            await run(.rename(entry: entry.id, name: typedName))
        } else {
            await run(.add(name: typedName, value: typedValue))
        }
    }

    public func remove() async {
        guard let entry, !isSending else { return }
        isRemoving = true
        defer { isRemoving = false }
        await run(.remove(entry: entry.id))
    }

    private func run(_ change: EntryChange) async {
        guard let model else { return }
        phase = .sending
        warning = nil
        do {
            model.replace(try await model.client.change(connectionID, list: list.id, change))
            value = ""
            phase = .done
        } catch ConnectionsError.signedOut {
            value = ""
            model.signOut()
            phase = .editing
        } catch {
            warning = ConnectionPage.wholeSentence(ConnectionsModel.sentence(error))
            phase = .failed
        }
    }

    /// "calendar" for "Calendars".
    private static func word(_ label: String) -> String {
        String(EntryListPage.one(label).drop { $0 != " " }.dropFirst())
    }
}
