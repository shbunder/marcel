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

    public static let listLock = "What you add goes straight to your family's Marcel at home. The AI never sees it."

    public static let lock = "Your sign-in goes straight to your family's Marcel at home and is kept locked there. "
        + "The AI never sees it."

    public init(_ connection: Connection, assistant: String, calendar: Calendar) {
        let name = connection.name
        let fields = connection.signIn.fields
        let family = fields.filter { $0.per == .family }
        let own = fields.filter { $0.per != .family }
        title = name
        subtitle = connection.description
        tools = connection.reads.map { ToolRow(summary: $0.summary, how: "Without asking") }
            + connection.writes.map { ToolRow(summary: $0.summary, how: "Asks you first") }
        buttons = []
        lists = connection.lists.map {
            ListLine(id: $0.id, title: $0.label, detail: $0.entries.isEmpty ? "None yet" : Self.joined($0.entries.map(\.name)))
        }
        if [.ownerOnly, .notForChildren, .waitingForOwner].contains(connection.state) { lists = [] }

        guard connection.isUnderstood else {
            lists = []
            body = .notInThisVersion("This version of the app cannot switch it on yet.")
            return
        }
        let onlyLists = connection.signIn.kind == .none && !lists.isEmpty
        switch connection.state {
        case .on where onlyLists, .off where onlyLists:
            body = .lists(lock: Self.listLock)
        case .off where connection.signIn.kind == .oauth:
            body = .off(signing: Line(title: "At \(name) itself",
                                      detail: "In a secure window. \(assistant) never sees your password"),
                        lock: Self.lock, laterNote: "Signing in at \(name) comes in a later version.")
            buttons = [Button(title: "Switch on and continue to \(name)", action: .none, isMain: true,
                              isEnabled: false)]
        case .off:
            body = .off(signing: Line(title: "You fill in", detail: Self.joined(fields.map(\.label))),
                        lock: Self.lock, laterNote: nil)
            buttons = [Button(title: family.isEmpty ? "Switch on and sign in" : "Set up for the family",
                              action: .openForm, isMain: true)]
        case .on:
            body = .on(given: own.map(Self.given), family: family.map(Self.given))
            switch connection.signIn.kind {
            case .form:
                buttons = [Button(title: own.isEmpty ? "Change" : "Sign in again", action: .openForm, isMain: false),
                           Button(title: "Switch off", action: .switchOff, isMain: false)]
            case .oauth:
                buttons = [Button(title: "Switch off", action: .switchOff, isMain: false)]
            default:
                break
            }
        case .stopped:
            subtitle = Self.stoppedOn(connection, calendar)
            body = .stopped(bold: "\(name) stopped working: \(Self.sentence(connection.stopped?.reason ?? ""))",
                            text: "That happens when a password was changed or withdrawn.",
                            note: "Until you sign in again, \(assistant) cannot use \(name). Nothing was lost.")
            buttons = [Button(title: "Sign in again", action: .openForm, isMain: true),
                       Button(title: "Switch off", action: .switchOff, isMain: false)]
        case .waitingForOwner:
            subtitle = "Not set up yet"
            body = .waiting(text: "\(name) is not set up for your family yet. The owner does that once, for "
                                + "everyone. After that you can switch it on here.",
                            lock: "There is nothing for you to fill in.")
        case .ownerOnly:
            body = .notAvailable("For the person who runs Marcel at home")
        case .notForChildren, .unknown:
            body = .notAvailable("For the adults in the family")
        }
    }

    private static func given(_ field: Connection.Field) -> Given {
        Given(label: field.label, value: field.secret ? "Kept locked" : "Given")
    }

    /// "A", "A and B", "A, B and C".
    static func joined(_ words: [String]) -> String {
        guard words.count > 1 else { return words.first ?? "" }
        return words.dropLast().joined(separator: ", ") + " and " + words[words.count - 1]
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

    /// "Stopped on 12 December", in the phone's time zone; "Stopped" when the time is not known.
    static func stoppedOn(_ connection: Connection, _ calendar: Calendar) -> String {
        guard let at = connection.stopped?.at else { return "Stopped" }
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_GB")
        format.calendar = calendar
        format.timeZone = calendar.timeZone
        format.dateFormat = "d MMMM"
        return "Stopped on \(format.string(from: at))"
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
        title = "Switch off \(name)?"
        if connection.signIn.fields.contains(where: { $0.per == .family }) {
            text = "You set this up for the whole family. Switching it off switches it off for everyone, and removes "
                + "what you filled in from your family's Marcel."
            choices = [Choice(title: "Keep it on", forget: nil), Choice(title: "Switch off for everyone", forget: false)]
        } else {
            text = "\(assistant) stops using \(name), and your sign-in is removed from your family's Marcel."
            choices = [Choice(title: "Keep it on", forget: nil), Choice(title: "Switch off", forget: false),
                       Choice(title: "Switch off and forget what \(assistant) learned", forget: true)]
        }
    }
}
