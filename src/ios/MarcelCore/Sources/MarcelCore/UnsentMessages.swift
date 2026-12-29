import Foundation

/// A message of the member that Marcel did not answer, as far as this phone knows. The backend keeps nothing of a
/// failed turn, so the phone keeps it until it is sent again or dismissed (ADR-015), from before the first try, so it
/// is still there when the app closes meanwhile (MAR-98).
public struct UnsentMessage: Codable, Equatable, Identifiable, Sendable {
    /// The id it was last sent under. The backend keeps a message it answered under that id.
    public var id: String
    /// The ids of the tries before that one. Nil when there was none.
    public var earlier: [String]?
    public var text: String
    /// Why it was not answered, in plain words: the backend's sentence, or the app's when the connection failed.
    public var reason: String
    /// The backend's code (`took_too_long`, `daily_limit`, `failed`), or `not_taken` for a message it did not take;
    /// nil when the connection failed.
    public var code: String?
    /// At the daily limit: when the family's new day begins, and sending it again can help (MAR-205).
    public var tryAgainAt: Date?
    /// Whose words these are. Nil for one kept before this was recorded.
    public var owner: UnsentOwner?
    /// The photos and files that go with it, with their bytes (MAR-242). Nil when there are none.
    public var attachments: [Attachment]?

    public init(id: String = UUID().uuidString, text: String, reason: String, code: String? = nil,
                earlier: [String]? = nil, tryAgainAt: Date? = nil, owner: UnsentOwner? = nil,
                attachments: [Attachment] = []) {
        self.id = id
        self.attachments = attachments.isEmpty ? nil : attachments
        self.earlier = earlier
        self.text = text
        self.reason = reason
        self.code = code
        self.tryAgainAt = tryAgainAt
        self.owner = owner
    }

    /// Every id it was sent under.
    public var ids: [String] { (earlier ?? []) + [id] }

    /// The backend's code for a message refused at the member's daily spending limit.
    public static let dailyLimit = "daily_limit"

    /// The code of a message the backend did not take: a photo or file too large, or of a kind it does not take.
    public static let notTaken = "not_taken"

    /// Sending it again cannot help while today's spending limit is reached, nor when the backend did not take what it
    /// carries (MAR-242).
    public var canTryAgain: Bool { code != Self.dailyLimit && code != Self.notTaken }

    /// From the family's new day on, the limit no longer holds: the message can be sent again, and what happened stays
    /// behind "What happened". True when it changed. One kept without a time (by an older version) is let go at once:
    /// the backend says again when the limit still holds.
    public mutating func liftLimit(at now: Date) -> Bool {
        guard code == Self.dailyLimit, (tryAgainAt ?? .distantPast) <= now else { return false }
        (code, tryAgainAt) = (nil, nil)
        return true
    }
}

/// Whose unsent messages they are: one member at one home server (MAR-205). A message is only ever shown to the member
/// who wrote it, also after the phone was refused and paired again.
public struct UnsentOwner: Codable, Equatable, Sendable {
    public var address: URL
    /// Nil for an older backend that does not say: then nobody can be told to be the same member.
    public var member: String?

    public init(address: URL, member: String?) {
        self.address = address
        self.member = member
    }

    /// Whether `other` is surely the same member at the same home server.
    func isSurely(_ other: UnsentOwner?) -> Bool {
        guard let other, member != nil else { return false }
        return self == other
    }
}

extension UnsentStore {
    /// A member paired: only their own messages are kept. Those of anyone else, and those whose writer is not known,
    /// go (MAR-98, MAR-205).
    public func keep(onlyOf owner: UnsentOwner) {
        let kept = load()
        let theirs = kept.filter { owner.isSurely($0.owner) }
        if theirs != kept { save(theirs) }
    }
}

extension UnsentStore {
    /// The paired member's store opens: messages kept before messages were marked are theirs, as they were before.
    public func claim(for owner: UnsentOwner) {
        let kept = load()
        let marked = kept.map { message in
            var marked = message
            if marked.owner == nil { marked.owner = owner }
            return marked
        }
        if marked != kept { save(marked) }
    }
}

/// The unsent messages of one member, in a store that may still hold another's (MAR-205): each message saved is marked
/// as theirs, and only theirs are given. One kept before messages were marked belongs to whoever is paired, as before.
public struct OwnedUnsentStore: UnsentStore {
    public let owner: UnsentOwner
    private let store: any UnsentStore

    public init(_ store: any UnsentStore, owner: UnsentOwner) {
        self.store = store
        self.owner = owner
    }

    public func load() -> [UnsentMessage] {
        store.load().compactMap { message in
            guard message.owner == nil || message.owner == owner else { return nil }
            var mine = message
            mine.owner = owner
            return mine
        }
    }

    public func save(_ messages: [UnsentMessage]) {
        store.save(messages.map { message in
            var mine = message
            mine.owner = owner
            return mine
        })
    }
}

/// Where unsent messages are kept between launches.
public protocol UnsentStore: Sendable {
    func load() -> [UnsentMessage]
    func save(_ messages: [UnsentMessage])
}

/// Unsent messages in UserDefaults. They are the member's own words, not a secret; the token never goes here. The bytes
/// of their photos and files are kept as files of their own in `folder`, by attachment id, with complete file
/// protection and out of the phone's backups (MAR-242): UserDefaults takes no value larger than 4 MB. A file no unsent
/// message holds any more is removed at the next save.
public struct UserDefaultsUnsentStore: UnsentStore, @unchecked Sendable {
    public static let key = "marcel.unsent"
    private let defaults: UserDefaults
    private let folder: URL?

    /// Where the bytes of unsent photos and files are kept on the phone.
    public static var defaultFolder: URL? {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first?
            // not shown: a folder's name
            .appending(path: "Unsent", directoryHint: .isDirectory)
    }

    public init(defaults: UserDefaults = .standard, folder: URL? = UserDefaultsUnsentStore.defaultFolder) {
        self.defaults = defaults
        self.folder = folder
    }

    public func load() -> [UnsentMessage] {
        guard let data = defaults.data(forKey: Self.key),
              var messages = try? JSONDecoder().decode([UnsentMessage].self, from: data) else { return [] }
        for at in messages.indices {
            messages[at].attachments = messages[at].attachments?.map { attachment in
                var attachment = attachment
                attachment.data = file(attachment.id).flatMap { try? Data(contentsOf: $0) }
                return attachment
            }
        }
        return messages
    }

    public func save(_ messages: [UnsentMessage]) {
        let attachments = messages.flatMap { $0.attachments ?? [] }
        keepFiles(of: attachments)
        let withoutBytes = messages.map { message in
            var message = message
            message.attachments = message.attachments?.map { attachment in
                var attachment = attachment
                attachment.data = nil
                return attachment
            }
            return message
        }
        guard let data = try? JSONEncoder().encode(withoutBytes) else { return }
        defaults.set(data, forKey: Self.key)
    }

    /// The file an attachment's bytes are kept in. Nil without a folder, or for an id that is not a plain name.
    private func file(_ id: String) -> URL? {
        guard let folder, !id.isEmpty, !id.contains("/"), !id.hasPrefix(".") else { return nil }
        return folder.appending(path: id, directoryHint: .notDirectory)
    }

    /// Writes the bytes not kept yet, and removes the files of attachments no unsent message holds.
    private func keepFiles(of attachments: [Attachment]) {
        guard var folder else { return }
        let manager = FileManager.default
        try? manager.createDirectory(at: folder, withIntermediateDirectories: true)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? folder.setResourceValues(values)
        for attachment in attachments {
            guard let data = attachment.data, let file = file(attachment.id),
                  !manager.fileExists(atPath: file.path(percentEncoded: false)) else { continue }
            try? data.write(to: file, options: [.atomic, .completeFileProtection])
        }
        let held = Set(attachments.map(\.id))
        for name in (try? manager.contentsOfDirectory(atPath: folder.path(percentEncoded: false))) ?? []
        where !held.contains(name) {
            try? manager.removeItem(at: folder.appending(path: name, directoryHint: .notDirectory))
        }
    }
}

/// Unsent messages in memory only, for the demo and for tests.
public final class MemoryUnsentStore: UnsentStore, @unchecked Sendable {
    private let lock = NSLock()
    private var kept: [UnsentMessage]

    public init(_ messages: [UnsentMessage] = []) {
        kept = messages
    }

    public func load() -> [UnsentMessage] { lock.withLock { kept } }
    public func save(_ messages: [UnsentMessage]) { lock.withLock { kept = messages } }
}

/// The unsent messages of each side chat, by the side chat's id (ADR-025). Each side chat keeps its own, as the
/// conversation does; disconnecting forgets them all.
public protocol SideUnsentStores: Sendable {
    func store(for id: String) -> any UnsentStore
    /// Forgets the unsent messages of every side chat.
    func forgetAll()
}

/// The side chats' unsent messages in one UserDefaults entry: a dictionary from the side chat's id to its messages.
public struct UserDefaultsSideUnsentStores: SideUnsentStores, @unchecked Sendable {
    public static let key = "marcel.unsent.sides"
    private let defaults: UserDefaults

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    public func store(for id: String) -> any UnsentStore {
        Side(id: id, owner: self)
    }

    public func forgetAll() {
        defaults.removeObject(forKey: Self.key)
    }

    /// One side chat's messages, within the entry of all of them.
    private struct Side: UnsentStore {
        let id: String
        let owner: UserDefaultsSideUnsentStores

        func load() -> [UnsentMessage] { owner.all()[id] ?? [] }

        func save(_ messages: [UnsentMessage]) {
            var kept = owner.all()
            kept[id] = messages.isEmpty ? nil : messages
            guard let data = try? JSONEncoder().encode(kept) else { return }
            owner.defaults.set(data, forKey: UserDefaultsSideUnsentStores.key)
        }
    }

    fileprivate func all() -> [String: [UnsentMessage]] {
        guard let data = defaults.data(forKey: Self.key) else { return [:] }
        return (try? JSONDecoder().decode([String: [UnsentMessage]].self, from: data)) ?? [:]
    }
}

/// The side chats' unsent messages in memory only, for the demo and for tests.
public final class MemorySideUnsentStores: SideUnsentStores, @unchecked Sendable {
    private let lock = NSLock()
    private var stores: [String: MemoryUnsentStore] = [:]

    public init() {}

    public func store(for id: String) -> any UnsentStore {
        lock.withLock {
            if let existing = stores[id] { return existing }
            let made = MemoryUnsentStore()
            stores[id] = made
            return made
        }
    }

    public func forgetAll() {
        lock.withLock { stores = [:] }
    }
}
