import Foundation
import MarcelCore

/// What one connection's screen shows, worked out from the answer alone (experience.md, "Building the connection
/// screens (KIT-4b)"): the title, the grey line, "What it does", the part that depends on the state, and the buttons.
public struct ConnectionPage: Equatable, Sendable {
    /// One row of "What it does": the tool's summary, and whether it runs without asking.
    public struct ToolRow: Equatable, Sendable {
        public var summary: String
        public var how: String
    }

    /// One row with a title and a grey line under it.
    public struct Line: Equatable, Sendable {
        public var title: String
        public var detail: String
    }

    /// One row of "Signed in with": the field's label, and "Given" or "Kept locked". Never the value.
    public struct Given: Equatable, Sendable {
        public var label: String
        public var value: String
    }

    /// One of the connection's lists: its label, and the names of the member's entries. Opens the list's screen.
    public struct ListLine: Equatable, Sendable, Identifiable {
        public var id: String
        public var title: String
        public var detail: String
    }

    public enum Body: Equatable, Sendable {
        /// Nothing to sign in to, only lists: the lists, then the lock sentence.
        case lists(lock: String)
        /// "Signing in" with one row, the lock sentence, and for OAuth the note that it comes later.
        case off(signing: Line, lock: String, laterNote: String?)
        /// "Signed in with" the member's fields, and for the owner "Set up by you, for everyone".
        case on(given: [Given], family: [Given])
        /// The amber box (`bold`, then `text`) and the sentence under it.
        case stopped(bold: String, text: String, note: String)
        case waiting(text: String, lock: String)
        /// A state or sign-in kind this version does not know.
        case notInThisVersion(String)
        /// Owner only, or not for children: listed, never opened.
        case notAvailable(String)

        /// Whether the lists are the body itself, not shown under it.
        var isLists: Bool { if case .lists = self { true } else { false } }
    }

    public struct Button: Equatable, Sendable {
        public enum Action: Equatable, Sendable {
            case openForm
            case switchOff
            /// Cannot be tapped.
            case none
        }

        public var title: String
        public var action: Action
        /// Filled with the avatar's second colour; the others are the neutral surface colour.
        public var isMain: Bool
        public var isEnabled = true
    }

    public var title: String
    public var subtitle: String
    public var tools: [ToolRow]
    public var body: Body
    /// The member's lists, each opening its own screen. Empty for a connection that is not open to the member.
    public var lists: [ListLine]
    /// Top to bottom. For a connection that is on, side by side.
    public var buttons: [Button]

    public static var listLock: String {
        String(localized: "What you add goes straight to your family's Marcel at home. The AI never sees it.", bundle: .module)
    }

    public static var lock: String {
        String(localized: "Your sign-in goes straight to your family's Marcel at home and is kept locked there. The AI never sees it.",
               bundle: .module)
    }

    public init(_ connection: Connection, assistant: String, calendar: Calendar) {
        let name = connection.name
        let fields = connection.signIn.fields
        let family = fields.filter { $0.per == .family }
        let own = fields.filter { $0.per != .family }
        title = name
        subtitle = connection.description
        tools = connection.reads.map { ToolRow(summary: $0.summary, how: String(localized: "Without asking", bundle: .module)) }
            + connection.writes.map { ToolRow(summary: $0.summary, how: String(localized: "Asks you first", bundle: .module)) }
        buttons = []
        lists = connection.lists.map {
            ListLine(id: $0.id, title: $0.label, detail: $0.entries.isEmpty ? String(localized: "None yet", bundle: .module) : Self.joined($0.entries.map(\.name)))
        }
        if [.ownerOnly, .notForChildren, .waitingForOwner].contains(connection.state) { lists = [] }

        guard connection.isUnderstood else {
            lists = []
            body = .notInThisVersion(String(localized: "This version of the app cannot switch it on yet.", bundle: .module))
            return
        }
        let onlyLists = connection.signIn.kind == .none && !lists.isEmpty
        switch connection.state {
        case .on where onlyLists, .off where onlyLists:
            body = .lists(lock: Self.listLock)
        case .off where connection.signIn.kind == .oauth:
            body = .off(signing: Line(title: String(localized: "At \(name) itself", bundle: .module),
                                      detail: String(localized: "In a secure window. \(assistant) never sees your password",
                                                     bundle: .module)),
                        lock: Self.lock,
                        laterNote: String(localized: "Signing in at \(name) comes in a later version.", bundle: .module))
            buttons = [Button(title: String(localized: "Switch on and continue to \(name)", bundle: .module), action: .none,
                              isMain: true,
                              isEnabled: false)]
        case .off:
            body = .off(signing: Line(title: String(localized: "You fill in", bundle: .module), detail: Self.joined(fields.map(\.label))),
                        lock: Self.lock, laterNote: nil)
            buttons = [Button(title: family.isEmpty ? String(localized: "Switch on and sign in", bundle: .module) : String(localized: "Set up for the family", bundle: .module),
                              action: .openForm, isMain: true)]
        case .on:
            body = .on(given: own.map(Self.given), family: family.map(Self.given))
            switch connection.signIn.kind {
            case .form:
                buttons = [Button(title: own.isEmpty ? String(localized: "Change", bundle: .module) : String(localized: "Sign in again", bundle: .module), action: .openForm,
                                  isMain: false),
                           Button(title: Self.switchOff, action: .switchOff, isMain: false)]
            case .oauth:
                buttons = [Button(title: Self.switchOff, action: .switchOff, isMain: false)]
            default:
                break
            }
        case .stopped:
            subtitle = Self.stoppedOn(connection, calendar)
            let reason = Self.sentence(connection.stopped?.reason ?? "")
            body = .stopped(bold: String(localized: "\(name) stopped working: \(reason)", bundle: .module),
                            text: String(localized: "That happens when a password was changed or withdrawn.", bundle: .module),
                            note: String(localized: "Until you sign in again, \(assistant) cannot use \(name). Nothing was lost.",
                                         bundle: .module))
            buttons = [Button(title: String(localized: "Sign in again", bundle: .module), action: .openForm, isMain: true),
                       Button(title: Self.switchOff, action: .switchOff, isMain: false)]
        case .waitingForOwner:
            subtitle = String(localized: "Not set up yet", bundle: .module)
            body = .waiting(text: String(localized: "\(name) is not set up for your family yet. The owner does that once, for everyone. After that you can switch it on here.",
                                         bundle: .module),
                            lock: String(localized: "There is nothing for you to fill in.", bundle: .module))
        case .ownerOnly:
            body = .notAvailable(String(localized: "For the person who runs Marcel at home", bundle: .module))
        case .notForChildren, .unknown:
            body = .notAvailable(String(localized: "For the adults in the family", bundle: .module))
        }
    }

    private static var switchOff: String { String(localized: "Switch off", bundle: .module) }

    private static func given(_ field: Connection.Field) -> Given {
        Given(label: field.label, value: field.secret ? String(localized: "Kept locked", bundle: .module)
                                                      : String(localized: "Given", bundle: .module))
    }

    /// "A", "A and B", "A, B and C".
    static func joined(_ words: [String]) -> String {
        guard words.count > 1 else { return words.first ?? "" }
        let first = words.dropLast().joined(separator: ", ")
        let last = words[words.count - 1]
        return String(localized: "\(first) and \(last)", bundle: .module)
    }

    /// Words from a service standing on their own: a capital first, a full stop last. A first word with a capital further
    /// on is a name ("iCloud") and keeps its spelling.
    static func wholeSentence(_ text: String) -> String {
        let isName = text.prefix { !$0.isWhitespace }.contains(where: \.isUppercase)
        return sentence(isName ? text : text.prefix(1).uppercased() + text.dropFirst())
    }

    /// A sentence ending in a full stop, without adding a second one.
    static func sentence(_ text: String) -> String {
        guard let last = text.last else { return text }
        return ".!?".contains(last) ? text : text + "."
    }

    /// "Stopped on 12 December", in the phone's time zone and the app's language ("Gestopt op 12 december");
    /// "Stopped" when the time is not known.
    static func stoppedOn(_ connection: Connection, _ calendar: Calendar) -> String {
        guard let at = connection.stopped?.at else { return String(localized: "Stopped", bundle: .module) }
        let format = DateFormatter()
        format.locale = AppLanguage.locale
        format.calendar = calendar
        format.timeZone = calendar.timeZone
        format.dateFormat = "d MMMM"
        return String(localized: "Stopped on \(format.string(from: at))", bundle: .module)
    }
}

/// The sheet that asks before switching a connection off.
public struct SwitchOffSheet: Equatable, Sendable {
    public struct Choice: Equatable, Sendable {
        public var title: String
        /// Nil: keep it on (closes the sheet). Otherwise what is sent: `{}` for false, `{"forget": true}` for true.
        public var forget: Bool?
    }

    public var title: String
    public var text: String
    public var choices: [Choice]

    public init(_ connection: Connection, assistant: String) {
        let name = connection.name
        title = String(localized: "Switch off \(name)?", bundle: .module)
        if connection.signIn.fields.contains(where: { $0.per == .family }) {
            text = String(localized: "You set this up for the whole family. Switching it off switches it off for everyone, and removes what you filled in from your family's Marcel.",
                          bundle: .module)
            choices = [Choice(title: String(localized: "Keep it on", bundle: .module), forget: nil),
                       Choice(title: String(localized: "Switch off for everyone", bundle: .module), forget: false)]
        } else {
            text = String(localized: "\(assistant) stops using \(name), and your sign-in is removed from your family's Marcel.",
                          bundle: .module)
            choices = [Choice(title: String(localized: "Keep it on", bundle: .module), forget: nil),
                       Choice(title: String(localized: "Switch off", bundle: .module), forget: false),
                       Choice(title: String(localized: "Switch off and forget what \(assistant) learned", bundle: .module),
                              forget: true)]
        }
    }
}
