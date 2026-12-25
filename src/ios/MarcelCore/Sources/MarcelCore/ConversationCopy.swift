import Foundation

/// The phone's copy of the member's conversation, as rows of the screen (MAR-141, ADR-026). The home server's is the
/// truth: this one only holds what the server gave, and can be thrown away and fetched again at any time.
///
/// It is one unbroken stretch up to the newest message. While more new messages came in than one page holds, the older
/// stretch waits in `rest` until the pages in between are in; what is missing is never shown as if nothing were.
struct ConversationCopy: Codable, Equatable, Sendable {
    /// Messages that follow each other, oldest first.
    struct Stretch: Codable, Equatable, Sendable {
        var messages: [ChatMessage] = []
        /// Where the messages before these begin at the server. Nil when these hold the very first one.
        var older: String?

        func index(of id: String?) -> Int? {
            guard let id else { return nil }
            return messages.firstIndex { $0.id == id }
        }
    }

    var newest: Stretch
    var rest: Stretch?
    /// The newest change it holds.
    var latest: ConversationMark?

    /// Takes the server's newest page in place of what is held from its first message on.
    mutating func take(newest page: Stretch, latest: ConversationMark?) {
        self.latest = latest
        let first = page.messages.first?.id
        if page.older == nil {
            (newest, rest) = (page, nil)
        } else if let at = newest.index(of: first) {
            newest.messages = newest.messages[..<at] + page.messages
        } else {
            // Of two gaps only the lower stretch is kept: what lay between them is asked again.
            rest = rest ?? newest
            newest = page
            joinTheRest()
        }
    }

    /// Takes the server's page just before the newest stretch.
    mutating func take(older page: Stretch) {
        newest = Stretch(messages: page.messages + newest.messages, older: page.older)
        joinTheRest()
    }

    /// Puts the older stretch before the newest one once the two meet.
    private mutating func joinTheRest() {
        guard let old = rest else { return }
        if let at = old.index(of: newest.messages.first?.id) {
            newest = Stretch(messages: old.messages[..<at] + newest.messages, older: old.older)
            rest = nil
        } else if newest.older == nil || newest.index(of: old.messages.first?.id) != nil {
            // The newest stretch holds all of it.
            rest = nil
        }
    }

    /// The member's reaction on the message by this id, wherever the copy holds it (MAR-244).
    mutating func react(to id: String, with emoji: String?) {
        if let at = newest.index(of: id) { newest.messages[at].reaction = emoji }
        if let at = rest?.index(of: id) { rest?.messages[at].reaction = emoji }
    }

    /// This copy without what left the conversation. Nil when it cannot be told what that is: it is filled again.
    func without(_ changes: ConversationChanges) -> ConversationCopy? {
        guard changes.fits else { return nil }
        var copy = self
        var came: Set<String> = []
        // What is dropped so far, for the changes that name the messages after the first one.
        var gone: Set<String> = []
        for change in changes.changes {
            if change.isAdded {
                came.insert(change.entry)
            } else if !came.contains(change.entry) {
                guard copy.cut(change.messages, gone: &gone) else { return nil }
            }
        }
        return copy
    }

    /// Drops everything from the first of these messages on: a message leaves only when the conversation goes another
    /// way from there. False when none of them is held, or nothing is left.
    private mutating func cut(_ ids: [String], gone: inout Set<String>) -> Bool {
        if ids.contains(where: gone.contains) { return true }
        if let at = newest.messages.firstIndex(where: { ids.contains($0.id) }) {
            gone.formUnion(newest.messages[at...].map(\.id))
            newest.messages.removeSubrange(at...)
        } else if let old = rest, let at = old.messages.firstIndex(where: { ids.contains($0.id) }) {
            gone.formUnion((old.messages[at...] + newest.messages).map(\.id))
            newest = Stretch(messages: Array(old.messages[..<at]), older: old.older)
            rest = nil
        } else {
            return false
        }
        return !newest.messages.isEmpty
    }
}

/// Where the copy is kept: one file, for one pairing.
///
/// - Locked with Apple's strongest file protection: it cannot be read while the phone is locked.
/// - Left out of iCloud and computer backups, and never logged.
/// - A file of another pairing is removed when this one opens. One that cannot be read counts as none.
public final class ConversationCopyFile: @unchecked Sendable {
    static let writing: Data.WritingOptions = [.atomic, .completeFileProtection]

    /// The copy with the pairing it belongs to.
    private struct Kept: Codable {
        var address: URL
        var pairedAt: Date?
        var copy: ConversationCopy
    }

    private let folder: URL
    private let file: URL
    private let paired: PairedBackend
    private let lock = NSLock()
    /// Guarded by `lock`.
    private var forgotten = false

    /// The app's own folder for it.
    public static let folder = URL.applicationSupportDirectory.appending(path: "Conversation")

    public init(folder: URL = ConversationCopyFile.folder, paired: PairedBackend) {
        self.folder = folder
        self.file = folder.appending(path: "conversation.json")
        self.paired = paired
    }

    func load() -> ConversationCopy? {
        lock.withLock {
            guard let data = try? Data(contentsOf: file),
                  let kept = try? JSONDecoder().decode(Kept.self, from: data) else { return nil }
            guard kept.address == paired.address, kept.pairedAt == paired.pairedAt else {
                try? FileManager.default.removeItem(at: file)
                return nil
            }
            return kept.copy
        }
    }

    /// Does nothing once forgotten. A copy that cannot be written (the phone is locked, or full) is written at the
    /// next change: until then the one before it stays.
    func save(_ copy: ConversationCopy) {
        lock.withLock {
            guard !forgotten else { return }
            let kept = Kept(address: paired.address, pairedAt: paired.pairedAt, copy: copy)
            guard let data = try? JSONEncoder().encode(kept) else { return }
            try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            // The folder first, so the file is never in a backup, not even for a moment.
            Self.leaveOutOfBackups(folder)
            try? data.write(to: file, options: Self.writing)
            Self.leaveOutOfBackups(file)
        }
    }

    /// Removes the copy for good: what still comes in for this pairing is not kept.
    func forget() {
        lock.withLock {
            forgotten = true
            try? FileManager.default.removeItem(at: file)
        }
    }

    private static func leaveOutOfBackups(_ url: URL) {
        var (url, values) = (url, URLResourceValues())
        values.isExcludedFromBackup = true
        try? url.setResourceValues(values)
    }
}
