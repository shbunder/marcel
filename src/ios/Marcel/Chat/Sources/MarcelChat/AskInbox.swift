import Foundation
import MarcelCore
import Observation
import UniformTypeIdentifiers

/// Where "Ask Marcel" leaves what the member said (MAR-235). Siri, a shortcut or the Action button runs the app's
/// intent, which opens the app and puts the words here; the conversation takes them as soon as it shows (straight
/// away, or after pairing and Face ID) and puts them in the message box. Nothing is sent by itself: the member reads
/// what Siri heard and taps send.
///
/// "Ask Marcel" in another app's share sheet (MAR-233) comes here too: the share extension leaves what was shared in
/// the `ShareTray`, the app takes it when it comes to the front, and the conversation puts words and links in the
/// message box and photos and PDFs above it, as the plus does.
@MainActor
@Observable
public final class AskInbox {
    /// The one inbox of the app, which the intent and the conversation share.
    public static let shared = AskInbox()

    /// What was said and not yet put in the message box. A newer question replaces an older one.
    public private(set) var asked: String?
    /// The photos and files shared and not yet put above the message box, oldest first.
    public private(set) var files: [SharedItem] = []
    /// Counts what came in, so the conversation sees a share of only a photo as well as words.
    public private(set) var arrivals = 0

    public init() {}

    /// Leaves the words for the conversation. Nothing but spaces is no question and changes nothing.
    public func ask(_ text: String) {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        asked = text
        arrivals += 1
    }

    /// Leaves what was shared: its words and links, one a line, as one question (a link that came as words too stands
    /// once), and its photos and files to go above the message box.
    public func share(_ items: [SharedItem]) {
        var lines: [String] = []
        for item in items {
            let line: String
            switch item {
            case .text(let text): line = text.trimmingCharacters(in: .whitespacesAndNewlines)
            case .link(let url): line = url.absoluteString
            case .file: files.append(item); continue
            }
            if !line.isEmpty, !lines.contains(line) { lines.append(line) }
        }
        if !lines.isEmpty {
            ask(lines.joined(separator: "\n"))
        } else if items.contains(where: { if case .file = $0 { true } else { false } }) {
            arrivals += 1
        }
    }

    /// Takes everything the share extension left in the tray.
    public func take(from tray: ShareTray) {
        share(tray.take())
    }

    /// Puts what was said in the message box, once, and what was shared above it. What the member had typed stays, the
    /// new words on a line after it. Returns whether there was anything.
    @discardableResult
    public func deliver(to chat: ChatModel) -> Bool {
        guard asked != nil || !files.isEmpty else { return false }
        if let text = asked {
            chat.draft = chat.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? text : chat.draft + "\n" + text
        }
        for case .file(let data, let type, let name) in files {
            if let attachment = AttachmentMaking.file(data, type: UTType(type), name: name) {
                chat.add(attachment)
            } else {
                chat.couldNotAdd(AttachmentMaking.unreadable)
            }
        }
        (asked, files) = (nil, [])
        return true
    }
}
