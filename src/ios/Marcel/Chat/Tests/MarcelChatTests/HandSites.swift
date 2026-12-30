import Foundation
import MarcelCore
import UIKit

/// A sites client the test drives: it answers as told and remembers every request.
final class HandSites: SitesClient, @unchecked Sendable {
    enum Asked: Equatable {
        case list
        case look(String)
        case signIn(String, name: String, userName: String, password: String)
        case confirm(String, name: String)
        case code(String, String)
        case done(String, Bool)
        case cancel(String)
        case password(String, String)
        case siteCode(String, String)
        case forget(String)
    }

    private let lock = NSLock()
    private var log: [Asked] = []
    private var listAnswer: Result<[Site], SitesError> = .success([])
    private var lookAnswer: Result<SiteLook, SitesError> = .success(HandSites.look)
    private var steps: [Result<SiteStep, SitesError>] = []
    private var siteAnswer: Result<Site, SitesError>?

    var asked: [Asked] { lock.withLock { log } }

    func listIs(_ sites: [Site]) { lock.withLock { listAnswer = .success(sites) } }
    func listFails(_ error: SitesError) { lock.withLock { listAnswer = .failure(error) } }
    func lookAnswers(_ answer: Result<SiteLook, SitesError>) { lock.withLock { lookAnswer = answer } }
    /// What the next steps answer, one after the other.
    func stepsAnswer(_ answers: Result<SiteStep, SitesError>...) { lock.withLock { steps = answers } }
    func siteAnswers(_ answer: Result<Site, SitesError>) { lock.withLock { siteAnswer = answer } }

    static let look = SiteLook(setUp: "s1", name: SiteName(name: "login.shop.test"), picture: SamplePicture.page)

    private func record<T>(_ asked: Asked, _ answer: () throws -> T) rethrows -> T {
        try lock.withLock {
            log.append(asked)
            return try answer()
        }
    }

    private func nextStep() throws -> SiteStep {
        guard !steps.isEmpty else { throw SitesError.unexpected(0) }
        return try steps.removeFirst().get()
    }

    func sites() async throws -> [Site] { try record(.list) { try listAnswer.get() } }
    func look(_ address: String) async throws -> SiteLook { try record(.look(address)) { try lookAnswer.get() } }

    func signIn(_ setUp: String, name: String, userName: String, password: String) async throws -> SiteStep {
        try record(.signIn(setUp, name: name, userName: userName, password: password)) { try nextStep() }
    }

    func confirm(_ setUp: String, name: String) async throws -> SiteStep {
        try record(.confirm(setUp, name: name)) { try nextStep() }
    }

    func code(_ setUp: String, code: String) async throws -> SiteStep {
        try record(.code(setUp, code)) { try nextStep() }
    }

    func done(_ setUp: String, signedIn: Bool) async throws -> [Site] {
        try record(.done(setUp, signedIn)) { try listAnswer.get() }
    }

    func cancel(_ setUp: String) async throws -> [Site] { try record(.cancel(setUp)) { try listAnswer.get() } }

    func password(site: String, password: String) async throws -> Site {
        try record(.password(site, password)) { try (siteAnswer ?? .failure(.unexpected(0))).get() }
    }

    func code(site: String, code: String) async throws -> Site {
        try record(.siteCode(site, code)) { try (siteAnswer ?? .failure(.unexpected(0))).get() }
    }

    func forget(site: String) async throws -> [Site] { try record(.forget(site)) { try listAnswer.get() } }
}

/// Made-up pictures of a site's pages, drawn the same every time.
enum SamplePicture {
    /// A sign-in page: a bar, two fields and a button.
    static let page = draw { context in
        UIColor(red: 0.15, green: 0.35, blue: 0.6, alpha: 1).setFill()
        context.fill(CGRect(x: 0, y: 0, width: 320, height: 36))
        UIColor(white: 0.85, alpha: 1).setFill()
        context.fill(CGRect(x: 40, y: 70, width: 240, height: 28))
        context.fill(CGRect(x: 40, y: 110, width: 240, height: 28))
        UIColor(red: 0.95, green: 0.55, blue: 0.1, alpha: 1).setFill()
        context.fill(CGRect(x: 40, y: 156, width: 240, height: 30))
    }

    /// A page after signing in: a bar and a list of parcels.
    static let signedIn = draw { context in
        UIColor(red: 0.15, green: 0.35, blue: 0.6, alpha: 1).setFill()
        context.fill(CGRect(x: 0, y: 0, width: 320, height: 36))
        UIColor(white: 0.8, alpha: 1).setFill()
        for row in 0..<4 { context.fill(CGRect(x: 24, y: 56 + row * 36, width: 272, height: 24)) }
    }

    private static func draw(_ shapes: (UIGraphicsImageRendererContext) -> Void) -> Data {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        return UIGraphicsImageRenderer(size: CGSize(width: 320, height: 200), format: format).pngData { context in
            UIColor.white.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 320, height: 200))
            shapes(context)
        }
    }
}

/// Kept sites as the home server would describe them.
enum SampleSite {
    static let ready = Site(id: "a1", name: "shop.test", signInNames: ["login.shop.test"],
                            userName: "anna@example.com", state: .ready)
    static let typeAgain = Site(id: "a2", name: "parcels.test", userName: "anna", state: .typeAgain)
    static let wait = Site(id: "a3", name: "library.test", userName: "anna.peeters", state: .wait,
                           waitUntil: Date(timeIntervalSince1970: 1_798_554_600))
    static let onAPage = Site(id: "a4", name: "tickets.test", userName: "anna@example.com", state: .passwordOnAPage)
    static let code = Site(id: "a5", name: "energy.test", userName: "A-20391", state: .code)

    static let all = [ready, typeAgain, wait, onAPage, code]

    /// The browser connection, which keeps them.
    static let browser = Connection(id: "browser", name: "Browser", description: "Looks things up on web sites",
                                    audience: "adults", icon: "globe", state: .on,
                                    reads: [.init(tool: "browser_look", summary: "I look things up on web sites")],
                                    signIn: .init(kind: .none), sites: true)
}
