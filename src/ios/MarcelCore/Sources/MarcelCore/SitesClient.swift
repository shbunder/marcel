import Foundation

/// The requests of "Sites Marcel signs in to" (MAR-359). Behind it is marcel-agent, which passes them on unread to the
/// family's connection service, or a stand-in.
public protocol SitesClient: Sendable {
    /// The member's kept sites.
    func sites() async throws -> [Site]
    /// Opens the address at home and finds its sign-in page: a set-up starts.
    func look(_ address: String) async throws -> SiteLook
    /// Signs in at the name the member said yes to, with what they typed.
    func signIn(_ setUp: String, name: String, userName: String, password: String) async throws -> SiteStep
    /// The member said yes to another name the password would be used at.
    func confirm(_ setUp: String, name: String) async throws -> SiteStep
    /// A code the site asked for while adding it.
    func code(_ setUp: String, code: String) async throws -> SiteStep
    /// Whether the member is signed in on the picture; only yes keeps the site.
    func done(_ setUp: String, signedIn: Bool) async throws -> [Site]
    func cancel(_ setUp: String) async throws -> [Site]
    /// The password of a kept site, typed again.
    func password(site: String, password: String) async throws -> Site
    /// A code a kept site asks for during a task.
    func code(site: String, code: String) async throws -> Site
    func forget(site: String) async throws -> [Site]
}

/// Why a sites request did not work.
public enum SitesError: Error, Equatable, Sendable {
    /// The backend no longer knows this phone's token. The app goes back to the welcome screen.
    case signedOut
    /// The home server, or the connection service behind it, could not be reached (503, or no network).
    case outOfReach
    /// The home server's address is not https: nothing is sent to it.
    case notHTTPS
    /// Sites are for the adults of the family (403).
    case adultsOnly
    /// The site or the step was refused (422): the code, and the English sentence for a code the app does not know.
    case refused(why: String, sentence: String)
    /// Any other refusal (400, 403, 404), with the answer's sentence.
    case error(String)
    /// An answer the app cannot read, or a status it does not expect.
    case unexpected(Int)

    /// The refusal's code, nil for anything else.
    public var why: String? {
        switch self {
        case .refused(let why, _): why
        case .adultsOnly: "adults-only"
        default: nil
        }
    }

    /// What the member reads: the app's own words for a code it knows, else the home server's.
    public var sentence: String {
        switch self {
        case .signedOut: ConnectionsError.signedOut.sentence
        case .outOfReach: ConnectionsError.outOfReach.sentence
        case .notHTTPS:
            String(localized: "Your family's Marcel is reached without https here, so no password is sent to it.",
                   bundle: .module)
        case .adultsOnly: Self.words("adults-only") ?? ""
        case .refused(let why, let sentence):
            Self.words(why) ?? (sentence.isEmpty ? ConnectionsError.unexpected(422).sentence : sentence)
        case .error(let sentence): sentence
        case .unexpected(let status): ConnectionsError.unexpected(status).sentence
        }
    }

    /// The app's own sentence for a refusal code, nil for one it does not know.
    public static func words(_ why: String) -> String? {
        switch why {
        case "not-https":
            String(localized: "Only addresses that begin with https can be added.", bundle: .module)
        case "no-sign-in-page":
            String(localized: "No sign-in page was found there. Type the address of the sign-in page itself.",
                   bundle: .module)
        case "not-opened":
            String(localized: "The site did not open. Check the address and try again.", bundle: .module)
        case "passkey-only":
            String(localized: "This site signs in with a passkey only, and a passkey cannot be handed on.",
                   bundle: .module)
        case "robot-check":
            String(localized: "This site asks to prove you are not a robot, so it cannot be signed in to for you.",
                   bundle: .module)
        case "refuses-browser":
            String(localized: "This site does not let the browser at home in.", bundle: .module)
        case "not-as-expected":
            String(localized: "Signing in did not go as expected. Try again later.", bundle: .module)
        case "cannot-sign-in":
            String(localized: "This site changes the password on its page before sending it, so it cannot be signed in to for you.",
                   bundle: .module)
        case "weak-password":
            String(localized: "This password is too short or used too often. Change it at the site first, to one you use nowhere else.",
                   bundle: .module)
        case "name-changed":
            String(localized: "The site now asks for your password at another name. Add it again to see which.",
                   bundle: .module)
        case "wrong-code":
            String(localized: "That code did not work. Type the newest one.", bundle: .module)
        case "wait":
            String(localized: "The password was refused twice. No new password is taken for an hour: try signing in on your phone first.",
                   bundle: .module)
        case "too-late":
            String(localized: "This took too long and was closed. Start again.", bundle: .module)
        case "adults-only":
            String(localized: "Only the adults of the family can add sites.", bundle: .module)
        case "app-only":
            String(localized: "A password for a site is typed in the app only.", bundle: .module)
        case "not-kept":
            String(localized: "This site is no longer kept.", bundle: .module)
        default: nil
        }
    }
}

/// The real client: marcel-agent's `/sites` requests, with the phone's app token.
///
/// A password is sent once, in the body of one request, and kept nowhere: not logged, not stored, and the session is
/// ephemeral, so nothing of a request or answer is written to disk. Nothing at all is sent to a home server whose
/// address is not https.
public struct BackendSites: SitesClient {
    public let address: URL
    private let tokens: any TokenSource
    let session: URLSession

    /// Opening a site at home can take a while: marcel-agent waits for the service, then answers 503 itself.
    static let wait: TimeInterval = 60

    public init(address: URL, tokens: any TokenSource, session: URLSession = URLSession(configuration: .ephemeral)) {
        self.address = address
        self.tokens = tokens
        self.session = session
    }

    public func sites() async throws -> [Site] {
        try await ask(["sites"], body: nil, read: Site.list(from:))
    }

    public func look(_ address: String) async throws -> SiteLook {
        try await ask(["sites", "look"], body: ["address": address], read: SiteLook.read(from:))
    }

    public func signIn(_ setUp: String, name: String, userName: String, password: String) async throws -> SiteStep {
        try await ask(["sites", "set-ups", setUp, "sign-in"],
                      body: ["name": name, "userName": userName, "password": password], read: SiteStep.read(from:))
    }

    public func confirm(_ setUp: String, name: String) async throws -> SiteStep {
        try await ask(["sites", "set-ups", setUp, "name"], body: ["name": name], read: SiteStep.read(from:))
    }

    public func code(_ setUp: String, code: String) async throws -> SiteStep {
        try await ask(["sites", "set-ups", setUp, "code"], body: ["code": code], read: SiteStep.read(from:))
    }

    public func done(_ setUp: String, signedIn: Bool) async throws -> [Site] {
        try await ask(["sites", "set-ups", setUp, "done"], body: ["signedIn": signedIn], read: Site.list(from:))
    }

    public func cancel(_ setUp: String) async throws -> [Site] {
        try await ask(["sites", "set-ups", setUp, "cancel"], body: [:], read: Site.list(from:))
    }

    public func password(site: String, password: String) async throws -> Site {
        try await ask(["sites", site, "password"], body: ["password": password], read: Site.one(from:))
    }

    public func code(site: String, code: String) async throws -> Site {
        try await ask(["sites", site, "code"], body: ["code": code], read: Site.one(from:))
    }

    public func forget(site: String) async throws -> [Site] {
        try await ask(["sites", site, "forget"], body: [:], read: Site.list(from:))
    }

    /// `parts`: each one path part, so a slash in an id is sent as %2F. A body makes it a POST.
    private func request(_ parts: [String], body: [String: Any]?) throws -> URLRequest {
        // Before anything else, the token included: a password never goes over plain http.
        guard address.scheme?.lowercased() == "https" else { throw SitesError.notHTTPS }
        let token: String?
        // A Keychain that cannot be read just now: as out of reach, tried again later (MAR-205).
        do { token = try tokens.appToken() } catch { throw SitesError.outOfReach }
        guard let token else { throw SitesError.signedOut }
        var url = address
        for part in parts { url = url.appending(component: part) }
        var request = URLRequest(url: url, timeoutInterval: Self.wait)
        request.sayLanguage()
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        if let body {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        return request
    }

    private func ask<T>(_ parts: [String], body: [String: Any]?, read: (Data) throws -> T) async throws -> T {
        let request = try request(parts, body: body)
        let (data, response): (Data, URLResponse)
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where error.code != .cancelled {
            throw SitesError.outOfReach
        }
        if HomeServer.outOfReach(response) { throw SitesError.outOfReach }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
        let text = { (key: String) -> String? in (object?[key] as? String).flatMap { $0.isEmpty ? nil : $0 } }
        switch status {
        case 200:
            guard let answer = try? read(data) else { throw SitesError.unexpected(status) }
            return answer
        case 401: throw SitesError.signedOut
        case 503: throw SitesError.outOfReach
        case 403 where text("why") == "adults-only": throw SitesError.adultsOnly
        case 422:
            guard let why = text("why") else { throw text("refused").map(SitesError.error) ?? .unexpected(status) }
            throw SitesError.refused(why: why, sentence: text("refused") ?? "")
        default: throw text("error").map(SitesError.error) ?? .unexpected(status)
        }
    }
}
