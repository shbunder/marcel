import Foundation
import Observation

/// What the welcome screen shows, one thing at a time: the two choices, then the camera or the paste field.
/// `pair` gets what was scanned or pasted and throws the reason it did not work; that sentence is shown as it is.
@MainActor @Observable
public final class WelcomeFlow {
    public enum Step: Equatable, Sendable {
        /// "Scan the code" and "Paste the link".
        case choose
        /// The camera, looking for the code.
        case scan
        /// The paste field and "Connect".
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
    public func paste() { go(.paste) }
    public func back() { go(.choose) }

    public var buttonTitle: String { working ? String(localized: "Connecting…", bundle: .module) : String(localized: "Connect", bundle: .module) }
    public var canConnect: Bool { !working && !Self.trimmed(pasted).isEmpty }

    /// "Connect": pairs with the pasted link.
    public func connect() async { await submit(pasted) }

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
