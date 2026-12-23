import Foundation
import Observation

/// What the welcome screen shows, one thing at a time: the two choices, then the camera or the paste field.
/// `pair` gets what was scanned or pasted and throws the reason it did not work; that sentence is shown as it is.
/// `clipboard` is what the phone has copied, read when "Paste the link" is tapped: that one tap pairs at once.
@MainActor @Observable
public final class WelcomeFlow {
    public enum Step: Equatable, Sendable {
        /// "Scan the code" and "Paste the link".
        case choose
        /// The camera, looking for the code.
        case scan
        /// The paste field and "Connect": there when nothing is copied, or when the copied link did not work.
        case paste
    }

    public internal(set) var step: Step = .choose
    public var pasted = ""
    public internal(set) var problem: String?
    var working = false

    private let pair: (String) async throws -> Void
    private let clipboard: () -> String?

    public init(pair: @escaping (String) async throws -> Void, clipboard: @escaping () -> String? = { nil }) {
        self.pair = pair
        self.clipboard = clipboard
    }

    public func scan() { go(.scan) }
    public func back() { go(.choose) }

    public var buttonTitle: String { working ? "Connecting…" : "Connect" }
    public var canConnect: Bool { !working && !Self.trimmed(pasted).isEmpty }

    /// "Connect": pairs with the pasted link.
    public func connect() async { await submit(pasted) }

    /// "Paste the link": pairs at once with what is copied. With nothing copied, the paste field shows instead and
    /// says so; a copied link that does not work stays in the field, to fix or try again.
    public func paste() async {
        let copied = Self.trimmed(clipboard() ?? "")
        go(.paste)
        guard !copied.isEmpty else {
            problem = "Nothing is copied. Copy the link you were sent, then tap Paste the link."
            return
        }
        pasted = copied
        await submit(copied)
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

    private static func trimmed(_ text: String) -> String { text.trimmingCharacters(in: .whitespacesAndNewlines) }
}
