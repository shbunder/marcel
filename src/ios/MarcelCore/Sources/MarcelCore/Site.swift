import Foundation

/// A web site the member keeps a user name and password for at home, so their assistant can sign in there by itself
/// and only look (MAR-359, ADR-031). The password is never part of it: it goes to the home server once, when typed,
/// and never comes back.
public struct Site: Equatable, Sendable, Identifiable {
    public var id: String
    /// The site's name, "shop.test".
    public var name: String
    /// The names at which the password is used, as the member said yes to them.
    public var signInNames: [String]
    public var userName: String
    public var state: State
    /// Until when no new password is taken. Only for `wait`; nil when the time could not be read.
    public var waitUntil: Date?

    public init(id: String, name: String, signInNames: [String] = [], userName: String = "", state: State,
                waitUntil: Date? = nil) {
        self.id = id
        self.name = name
        self.signInNames = signInNames
        self.userName = userName
        self.state = state
        self.waitUntil = waitUntil
    }

    public enum State: Hashable, Sendable {
        /// Signing in works.
        case ready
        /// The password did not work: the member types it again.
        case typeAgain
        /// Two refusals: no new password until `waitUntil`.
        case wait
        /// The password stood on a page of the site: changed there, then typed again.
        case passwordOnAPage
        /// The site asks for a code.
        case code
        case unknown(String)

        public init(_ raw: String) {
            switch raw {
            case "ready": self = .ready
            case "type-again": self = .typeAgain
            case "wait": self = .wait
            case "password-on-a-page": self = .passwordOnAPage
            case "code": self = .code
            default: self = .unknown(raw)
            }
        }
    }
}

/// A name at which the password would be used, to ask the member about.
public struct SiteName: Equatable, Sendable {
    /// As the site has it.
    public var name: String
    /// As the member reads it.
    public var shownName: String
    /// The name has letters outside the plain alphabet, and may imitate another site.
    public var foreign: Bool

    public init(name: String, shownName: String? = nil, foreign: Bool = false) {
        self.name = name
        self.shownName = shownName ?? name
        self.foreign = foreign
    }
}

/// What the home server found at an address: the set-up it opened, the sign-in page's name and its picture.
public struct SiteLook: Equatable, Sendable {
    public var setUp: String
    public var name: SiteName
    /// A PNG of the sign-in page. Nil when none came or it could not be read.
    public var picture: Data?

    public init(setUp: String, name: SiteName, picture: Data? = nil) {
        self.setUp = setUp
        self.name = name
        self.picture = picture
    }
}

/// What comes after a step of adding a site.
public enum SiteStep: Equatable, Sendable {
    /// The page after signing in, with the question "Are you signed in here?".
    case signedIn(picture: Data?)
    /// The site asks for a code.
    case code
    /// The password would also be used at this name: the member is asked about it too.
    case name(SiteName)
}

// MARK: Reading the answers

extension Site {
    /// The `sites` of an answer; an entry without an id is left out.
    public static func list(from data: Data) throws -> [Site] {
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let list = object["sites"] as? [Any] else { throw SiteAnswerUnreadable() }
        return list.compactMap { ($0 as? [String: Any]).flatMap(site) }
    }

    /// The `site` of an answer.
    public static func one(from data: Data) throws -> Site {
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let site = (object["site"] as? [String: Any]).flatMap(site) else { throw SiteAnswerUnreadable() }
        return site
    }

    private static func site(_ s: [String: Any]) -> Site? {
        guard let id = s["id"] as? String, !id.isEmpty else { return nil }
        return Site(id: id, name: s["name"] as? String ?? id,
                    signInNames: (s["signInNames"] as? [Any])?.compactMap { $0 as? String } ?? [],
                    userName: s["userName"] as? String ?? "",
                    state: State(s["state"] as? String ?? ""),
                    waitUntil: (s["waitUntil"] as? String).flatMap(Connection.time))
    }
}

extension SiteLook {
    public static func read(from data: Data) throws -> SiteLook {
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let setUp = object["setUp"] as? String, !setUp.isEmpty,
              let name = SiteName.read(object) else { throw SiteAnswerUnreadable() }
        return SiteLook(setUp: setUp, name: name, picture: SiteStep.picture(object))
    }
}

extension SiteName {
    static func read(_ object: [String: Any]) -> SiteName? {
        guard let name = object["name"] as? String, !name.isEmpty else { return nil }
        let shown = (object["shownName"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        // A flag that cannot be read warns: a warning too many does no harm, one too few might.
        let foreign = object["foreign"].map { ($0 as? Bool) ?? true } ?? false
        return SiteName(name: name, shownName: shown, foreign: foreign)
    }
}

extension SiteStep {
    public static func read(from data: Data) throws -> SiteStep {
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw SiteAnswerUnreadable()
        }
        switch object["next"] as? String {
        case "signed-in?": return .signedIn(picture: picture(object)) // not shown: a word of the answer
        case "code": return .code
        case "name":
            guard let name = SiteName.read(object) else { throw SiteAnswerUnreadable() }
            return .name(name)
        default: throw SiteAnswerUnreadable()
        }
    }

    static func picture(_ object: [String: Any]) -> Data? {
        (object["picture"] as? String).flatMap { Data(base64Encoded: $0, options: .ignoreUnknownCharacters) }
    }
}

/// An answer about sites that cannot be read.
struct SiteAnswerUnreadable: Error {}
