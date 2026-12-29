import Foundation

/// Which Marcel this is (MAR-356): the family's, or Marcel Test beside it on the same iPhone. They are one app from one
/// code, built with names of their own, so that they share nothing: not the App Group, the Keychain or the link the
/// widget and the share extension open the app with. The build writes the names into the Info.plist of the app and of
/// each extension (MARCEL_* in Marcel.xcodeproj, Config/MarcelTest.xcconfig); this reads them from there.
public struct AppEdition: Equatable, Sendable {
    /// The App Group the app and its extensions share, and no other app.
    public let appGroup: String
    /// Where in the Keychain the app token is kept.
    public let keychainService: String
    /// The app's own link scheme, as in `marcel://conversation`.
    public let urlScheme: String

    public static let family = AppEdition(appGroup: "group.com.shbunder.marcel",
                                          keychainService: "com.shbunder.marcel.app-token", urlScheme: "marcel")

    /// The Marcel this code runs in: the names in its own Info.plist. A bundle without them, such as the packages'
    /// tests, is the family's Marcel.
    public static let current = AppEdition(info: Bundle.main.infoDictionary)

    public init(appGroup: String, keychainService: String, urlScheme: String) {
        self.appGroup = appGroup
        self.keychainService = keychainService
        self.urlScheme = urlScheme
    }

    /// The names in an Info.plist; each missing or empty one is the family's.
    public init(info: [String: Any]?) {
        func name(_ key: String, _ otherwise: String) -> String {
            guard let value = info?[key] as? String, !value.isEmpty, !value.contains("$(") else { return otherwise }
            return value
        }
        let group = "MarcelAppGroup" // not shown: an Info.plist key
        let keychain = "MarcelKeychainService" // not shown: an Info.plist key
        let scheme = "MarcelURLScheme" // not shown: an Info.plist key
        self.init(appGroup: name(group, Self.family.appGroup),
                  keychainService: name(keychain, Self.family.keychainService),
                  urlScheme: name(scheme, Self.family.urlScheme))
    }

    /// A link that opens this Marcel, and never the other: `<scheme>://<place>`.
    public func link(_ place: String) -> URL {
        URL(string: "\(urlScheme)://\(place)")!
    }
}
