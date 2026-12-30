import Foundation

/// One thing shared with "Ask Marcel" from another app's share sheet (MAR-233): words, a link, or a file's bytes with
/// its kind (a uniform type identifier such as `public.jpeg` or `com.adobe.pdf`) and, when it has one, its name.
public enum SharedItem: Codable, Equatable, Sendable {
    case text(String)
    case link(URL)
    case file(Data, type: String, name: String?)
}

/// Where the share extension leaves what was shared until the app takes it (MAR-233): a folder in the App Group both
/// carry, one file a share, taken out in the order they were made. Nothing else is in it: no address, no token.
public struct ShareTray: Sendable {
    /// The App Group the app and its share extension carry in their entitlements.
    public static let appGroup = UserDefaultsWidgetShelf.appGroup
    /// The link the extension opens the app with after it shared. The app takes the tray whenever it comes to the front,
    /// so the link only needs to bring it there.
    public static let opensApp = AppEdition.current.link("share")
    private static let suffix = "share"

    private let folder: URL

    public init(folder: URL) {
        self.folder = folder
    }

    /// The tray in the App Group; nil where the App Group is missing (a build without the entitlement).
    public static var shared: ShareTray? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroup)
            // not shown: a folder's name
            .map { ShareTray(folder: $0.appending(path: "Shared", directoryHint: .isDirectory)) }
    }

    /// Leaves one share. Nothing shared leaves nothing.
    public func put(_ items: [SharedItem]) throws {
        guard !items.isEmpty else { return }
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        // The time first, so the names sort in the order the shares were made.
        let name = String(format: "%017.6f", Date().timeIntervalSince1970) + "-" + UUID().uuidString
        try JSONEncoder().encode(items).write(to: folder.appending(path: "\(name).\(Self.suffix)"), options: .atomic)
    }

    /// Everything shared since the last time, oldest first, and empties the tray. A share that cannot be read is
    /// dropped: it would otherwise come back every time.
    public func take() -> [SharedItem] {
        let names = (try? FileManager.default.contentsOfDirectory(atPath: folder.path())) ?? []
        return names.filter { $0.hasSuffix(".\(Self.suffix)") }.sorted().flatMap { name -> [SharedItem] in
            let file = folder.appending(path: name)
            defer { try? FileManager.default.removeItem(at: file) }
            return (try? Data(contentsOf: file)).flatMap { try? JSONDecoder().decode([SharedItem].self, from: $0) } ?? []
        }
    }
}
