import Foundation
import Observation

/// What the welcome screen shows, one thing at a time: the two choices, then the camera or the paste field.
/// `pair` gets what was scanned or pasted and throws the reason it did not work; that sentence is shown as it is.
/// "Paste" is the system's paste button: iOS hands over what is copied with no "Allow Paste" question, so that one tap
/// pairs at once (MAR-209). Copied text that is no pairing link is never put on screen: it may be a password.
@MainActor @Observable
public final class WelcomeFlow {
    public enum Step: Equatable, Sendable {
        /// "Scan the code", "Paste" and "Type the link".
        case choose
        /// The camera, looking for the code.
        case scan
        /// The link field and "Connect": to type the link in, or when what was pasted did not work.
        case paste
    }

    public internal(set) var step: Step = .choose
    public var pasted = ""
    public internal(set) var problem: String?
    var working = false

    private let pair: (String) async throws -> Void

    public init(pair: @escaping (String) async throws -> Void) {
        self.pair = pair
    }

    public func scan() { go(.scan) }
    /// "Type the link": the field, empty.
    public func type() { go(.paste) }
    public func back() { go(.choose) }

    public var buttonTitle: String { working ? String(localized: "Connecting…", bundle: .module) : String(localized: "Connect", bundle: .module) }
    public var canConnect: Bool { !working && !Self.trimmed(pasted).isEmpty }

    /// "Connect": pairs with the pasted link.
    public func connect() async { await submit(pasted) }

    /// "Paste": pairs at once with what was copied (the paste button gives each copied text). A pairing link among the
    /// words of a copied message is the one used. When it does not work, the link field shows why, with the link in it
    /// to fix, but only when it is a pairing link.
    public func paste(_ copied: [String]) async {
        let words = copied.flatMap { $0.split(whereSeparator: \.isWhitespace).map(String.init) }
        guard let text = words.first(where: Self.isALink) ?? copied.map(Self.trimmed).first(where: { !$0.isEmpty })
        else {
            go(.paste)
            problem = String(localized: "Nothing is copied. Copy the link you were sent, then tap Paste.", bundle: .module)
            return
        }
        await submit(text)
        guard let problem else { return }
        go(.paste)
        pasted = Self.isALink(text) ? text : ""
        self.problem = problem
    }

    /// The camera read a code.
    public func scanned(_ code: String) async { await submit(code) }

    private func go(_ next: Step) {
        step = next
        problem = nil
    }

    private func submit(_ text: String) async {
        let text = Self.trimmed(text)
        guard !working, !text.isEmpty else { return }
        working = true
        problem = nil
        do { try await pair(text) } catch { problem = error.localizedDescription }
        working = false
    }

    /// Looks like a pairing link (`https://…/pair#…`), whether or not it still works: only that may be shown.
    private static func isALink(_ text: String) -> Bool {
        guard let parts = URLComponents(string: text), let scheme = parts.scheme?.lowercased() else { return false }
        return ["https", "http"].contains(scheme) && parts.path.hasSuffix("/pair") && !(parts.fragment ?? "").isEmpty
    }

    private static func trimmed(_ text: String) -> String { text.trimmingCharacters(in: .whitespacesAndNewlines) }
}
