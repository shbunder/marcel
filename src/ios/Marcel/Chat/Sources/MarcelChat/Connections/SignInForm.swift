import Foundation
import MarcelCore
import Observation

/// The sign-in form of one connection, drawn from its fields (experience.md, "The form", "Refused").
///
/// What the member types is kept only here, only while the form is open, and only until it is sent: a sign-in that
/// works empties every field, a refusal empties the secret ones. Nothing of it is logged or stored on the phone.
/// Out of reach is the one case that keeps what was typed, as the spec asks, so the member can try again.
@MainActor
@Observable
public final class SignInForm {
    public enum Phase: Equatable, Sendable {
        case editing
        case sending
        /// The service did not accept it (422).
        case refused
        /// Any other refusal, or out of reach.
        case failed
        /// It worked: the "<name> is on" screen.
        case switchedOn
    }

    /// The amber box at the top: a bold sentence (for a refusal), then the text.
    public struct Warning: Equatable, Sendable {
        public var bold: String?
        public var text: String
    }

    /// A group of fields, with its small grey label when the owner fills in both kinds.
    public struct Section: Equatable, Sendable, Identifiable {
        public var label: String?
        public var fields: [Connection.Field]
        public var id: String { label ?? "" }
    }

    public let connection: Connection
    /// What is typed in each field, by the field's name.
    public var values: [String: String] = [:]
    public private(set) var phase: Phase = .editing
    public private(set) var warning: Warning?

    @ObservationIgnored private weak var model: ConnectionsModel?
    @ObservationIgnored private let assistant: String

    init(connection: Connection, model: ConnectionsModel) {
        self.connection = connection
        self.model = model
        self.assistant = model.assistantName
    }

    private var fields: [Connection.Field] { connection.signIn.fields }
    private var family: [Connection.Field] { fields.filter { $0.per == .family } }
    private var own: [Connection.Field] { fields.filter { $0.per != .family } }
    /// The owner sets up a connection with family fields; only the owner is shown them.
    private var isFamily: Bool { !family.isEmpty }

    public var title: String {
        isFamily ? String(localized: "Set up \(connection.name)", bundle: .module)
                 : String(localized: "Sign in to \(connection.name)", bundle: .module)
    }
    public var subtitle: String { isFamily ? String(localized: "Once, for the whole family", bundle: .module) : connection.description }

    public var sections: [Section] {
        guard isFamily, !own.isEmpty else { return [Section(label: nil, fields: fields)] }
        return [Section(label: String(localized: "For the whole family", bundle: .module), fields: family),
                Section(label: String(localized: "Just for you", bundle: .module), fields: own)]
    }

    public var lock: String {
        isFamily
            ? String(localized: "You give this once, for everyone. It is kept locked at your family's Marcel at home. The AI never sees it.",
                     bundle: .module)
            : ConnectionPage.lock
    }

    public var buttonTitle: String {
        if phase == .refused { return String(localized: "Try again", bundle: .module) }
        return isFamily ? String(localized: "Set up for the family", bundle: .module) : String(localized: "Connect", bundle: .module)
    }

    public var isSending: Bool { phase == .sending }

    /// Every field has text, and nothing is being sent.
    public var canSend: Bool {
        !isSending && fields.allSatisfy { !(values[$0.name] ?? "").trimmingCharacters(in: .whitespaces).isEmpty }
    }

    /// "Where do I get the app password?", for a field with a link.
    public func linkTitle(_ field: Connection.Field) -> String? {
        field.link == nil ? nil : String(localized: "Where do I get the \(field.label.lowercased())?", bundle: .module)
    }

    /// A secret field after a refusal: emptied, with an amber outline.
    public func isOutlined(_ field: Connection.Field) -> Bool {
        phase == .refused && field.secret
    }

    public var switchedOnTitle: String { String(localized: "\(connection.name) is on", bundle: .module) }
    public var switchedOnLine: String { String(localized: "\(assistant) can use it from now on.", bundle: .module) }

    /// Sends every field shown, and only those. Does nothing while a field is empty or a sign-in is on its way.
    public func send() async {
        guard canSend, let model else { return }
        let sent = Dictionary(uniqueKeysWithValues: fields.map { ($0.name, values[$0.name] ?? "") })
        phase = .sending
        warning = nil
        do {
            let now = try await model.client.signIn(connection.id, values: sent)
            values = [:]
            model.replace(now)
            phase = .switchedOn
        } catch ConnectionsError.refused(let why) {
            for field in fields where field.secret { values[field.name] = "" }
            warning = Warning(bold: ConnectionPage.wholeSentence(why), text: String(localized: "Check what you filled in and try again.", bundle: .module))
            phase = .refused
        } catch ConnectionsError.signedOut {
            values = [:]
            model.signOut()
            phase = .editing
        } catch {
            warning = Warning(bold: nil, text: ConnectionsModel.sentence(error))
            phase = .failed
        }
    }
}
