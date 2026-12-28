import Foundation

/// What the home-screen widget shows (APP-WIDGET): the member's assistant's name, for "Ask Juno", and the short code of
/// its avatar. Nothing else: no address, no token, no conversation. The app writes it; the widget only reads it.
public struct WidgetCard: Codable, Equatable, Sendable {
    public var name: String
    /// The avatar's short code (`frog`); nil until one is picked, which the widget draws as the stand-in.
    public var avatar: String?

    public init(name: String, avatar: String? = nil) {
        self.name = name
        self.avatar = avatar
    }

    /// The card for a paired phone: its assistant, or Marcel for an older backend that names none.
    public init(_ backend: PairedBackend) {
        let assistant = backend.assistant ?? .marcel
        self.init(name: assistant.name, avatar: assistant.avatar)
    }
}

/// Where the widget's card is kept, between the app and the widget.
public protocol WidgetShelf: Sendable {
    func load() -> WidgetCard?
    /// Keeps `card`, or takes it away for nil. Tells the widget to draw again only when the card changed.
    func save(_ card: WidgetCard?)
}

/// The real one: the UserDefaults of the App Group the app and its widget share. `changed` tells the widget to draw
/// again (in the app, WidgetKit's reload); a store that only reads, as the widget's, passes nothing.
public struct UserDefaultsWidgetShelf: WidgetShelf, @unchecked Sendable {
    /// The App Group both the app and the widget carry in their entitlements.
    public static let appGroup = "group.com.shbunder.marcel"
    public static let key = "marcel.widgetCard"
    private let defaults: UserDefaults
    private let changed: @Sendable () -> Void

    public init(defaults: UserDefaults = UserDefaults(suiteName: appGroup) ?? .standard,
                changed: @escaping @Sendable () -> Void = {}) {
        self.defaults = defaults
        self.changed = changed
    }

    public func load() -> WidgetCard? {
        defaults.data(forKey: Self.key).flatMap { try? JSONDecoder().decode(WidgetCard.self, from: $0) }
    }

    public func save(_ card: WidgetCard?) {
        guard card != load() else { return }
        if let card, let data = try? JSONEncoder().encode(card) {
            defaults.set(data, forKey: Self.key)
        } else {
            defaults.removeObject(forKey: Self.key)
        }
        changed()
    }
}

/// No widget: what tests and the demo use unless they say otherwise.
public struct NoWidgetShelf: WidgetShelf {
    public init() {}
    public func load() -> WidgetCard? { nil }
    public func save(_ card: WidgetCard?) {}
}
