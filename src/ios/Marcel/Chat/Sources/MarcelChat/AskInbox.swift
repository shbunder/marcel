import Foundation
import Observation

/// Where "Ask Marcel" leaves what the member said (MAR-235). Siri, a shortcut or the Action button runs the app's
/// intent, which opens the app and puts the words here; the conversation takes them as soon as it shows (straight
/// away, or after pairing and Face ID) and puts them in the message box. Nothing is sent by itself: the member reads
/// what Siri heard and taps send.
@MainActor
@Observable
public final class AskInbox {
    /// The one inbox of the app, which the intent and the conversation share.
    public static let shared = AskInbox()

    /// What was said and not yet put in the message box. A newer question replaces an older one.
    public private(set) var asked: String?

    public init() {}

    /// Leaves the words for the conversation. Nothing but spaces is no question and changes nothing.
    public func ask(_ text: String) {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        asked = text
    }

    /// Puts what was said in the message box, once. What the member had typed stays, the spoken words on a line
    /// after it. Returns whether there was anything.
    @discardableResult
    public func deliver(to chat: ChatModel) -> Bool {
        guard let text = asked else { return false }
        asked = nil
        chat.draft = chat.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? text : chat.draft + "\n" + text
        return true
    }
}
