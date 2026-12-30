import Foundation
import XCTest

@testable import MarcelCore

/// The kept sites' answers (MAR-359), read tolerantly, and the `browser` connection's `sites`.
final class SiteDecodingTests: XCTestCase {
    func testAListOfSitesInEveryStateIsRead() throws {
        let sites = try Site.list(from: Data(#"""
            {"sites": [
              {"id": "a1", "name": "shop.test", "signInNames": ["login.shop.test"], "userName": "anna@example.com",
               "state": "ready", "waitUntil": null},
              {"id": "a2", "name": "b.test", "state": "type-again"},
              {"id": "a3", "name": "c.test", "state": "wait", "waitUntil": "2026-12-29T14:30:00+00:00"},
              {"id": "a4", "name": "d.test", "state": "password-on-a-page"},
              {"id": "a5", "name": "e.test", "state": "code"},
              {"id": "a6", "state": "paused", "signInNames": [7, "x.test"]},
              {"name": "no id"}, 7
            ]}
            """#.utf8))

        XCTAssertEqual(sites.map(\.id), ["a1", "a2", "a3", "a4", "a5", "a6"])
        XCTAssertEqual(sites[0], Site(id: "a1", name: "shop.test", signInNames: ["login.shop.test"],
                                      userName: "anna@example.com", state: .ready))
        XCTAssertEqual(sites.map(\.state), [.ready, .typeAgain, .wait, .passwordOnAPage, .code, .unknown("paused")])
        XCTAssertEqual(sites[2].waitUntil, Date(timeIntervalSince1970: 1_798_554_600))
        XCTAssertEqual(sites[5].name, "a6")
        XCTAssertEqual(sites[5].signInNames, ["x.test"])
    }

    func testAnAnswerWithoutSitesCannotBeRead() {
        XCTAssertThrowsError(try Site.list(from: Data(#"{"site": {}}"#.utf8)))
        XCTAssertThrowsError(try Site.one(from: Data(#"{"site": {"name": "no id"}}"#.utf8)))
    }

    func testALookIsReadWithItsPicture() throws {
        let look = try SiteLook.read(from: Data(#"""
            {"setUp": "s1", "name": "login.shop.test", "shownName": "login.shop.test", "foreign": false,
             "picture": "\#(Data("png".utf8).base64EncodedString())"}
            """#.utf8))

        XCTAssertEqual(look, SiteLook(setUp: "s1", name: SiteName(name: "login.shop.test"), picture: Data("png".utf8)))
    }

    func testAForeignFlagThatCannotBeReadWarns() throws {
        let look = try SiteLook.read(from: Data(#"{"setUp": "s1", "name": "xn--shp-5qa.test", "shownName": "shöp.test", "foreign": "?"}"#.utf8))

        XCTAssertEqual(look.name, SiteName(name: "xn--shp-5qa.test", shownName: "shöp.test", foreign: true))
        XCTAssertNil(look.picture)
    }

    func testEachNextStepIsRead() throws {
        func step(_ json: String) throws -> SiteStep { try SiteStep.read(from: Data(json.utf8)) }

        XCTAssertEqual(try step(#"{"next": "signed-in?", "picture": "\#(Data("p".utf8).base64EncodedString())"}"#),
                       .signedIn(picture: Data("p".utf8)))
        XCTAssertEqual(try step(#"{"next": "code"}"#), .code)
        XCTAssertEqual(try step(#"{"next": "name", "name": "auth.shop.test", "shownName": "auth.shop.test", "foreign": false}"#),
                       .name(SiteName(name: "auth.shop.test")))
        XCTAssertThrowsError(try step(#"{"next": "name"}"#))
        XCTAssertThrowsError(try step(#"{"next": "dance"}"#))
    }

    func testAConnectionSaysWhetherItKeepsSites() throws {
        let read = try Connection.list(from: Data(#"""
            {"connections": [
              {"id": "browser", "state": "on", "signIn": {"kind": "none"}, "sites": true},
              {"id": "mail", "state": "on", "signIn": {"kind": "none"}},
              {"id": "odd", "state": "on", "signIn": {"kind": "none"}, "sites": "yes"}
            ]}
            """#.utf8))

        XCTAssertEqual(read.map(\.sites), [true, false, false])
    }
}

/// The requests, with the phone's token, and nothing at all to a home server reached over plain http.
final class SitesRequestTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var client: BackendSites!

    private static let site = #"{"id": "a1", "name": "shop.test", "signInNames": ["login.shop.test"], "userName": "anna", "state": "ready", "waitUntil": null}"#
    private static let list = #"{"sites": [\#(site)]}"#
    private static let secret = "made-up-Pa55word-359"

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        client = BackendSites(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                              session: server.session)
    }

    private func failure(_ work: () async throws -> Any) async -> SitesError? {
        do {
            _ = try await work()
            return nil
        } catch {
            return error as? SitesError
        }
    }

    func testTheListIsAskedForWithThePhonesToken() async throws {
        server.on("GET /sites", .json(200, Self.list))

        let sites = try await client.sites()

        XCTAssertEqual(sites.map(\.id), ["a1"])
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.method, "GET")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Accept-Language"], "en")
    }

    func testEachStepGoesToItsPathWithItsBody() async throws {
        let next = #"{"next": "code"}"#
        server.on("POST /sites/look", .json(200, #"{"setUp": "s1", "name": "login.shop.test", "shownName": "login.shop.test", "foreign": false, "picture": ""}"#))
        server.on("POST /sites/set-ups/s1/sign-in", .json(200, next))
        server.on("POST /sites/set-ups/s1/name", .json(200, next))
        server.on("POST /sites/set-ups/s1/code", .json(200, next))
        server.on("POST /sites/set-ups/s1/done", .json(200, Self.list))
        server.on("POST /sites/set-ups/s1/cancel", .json(200, Self.list))
        server.on("POST /sites/a1/password", .json(200, #"{"site": \#(Self.site)}"#))
        server.on("POST /sites/a1/code", .json(200, #"{"site": \#(Self.site)}"#))
        server.on("POST /sites/a1/forget", .json(200, #"{"sites": []}"#))

        _ = try await client.look("https://shop.test")
        _ = try await client.signIn("s1", name: "login.shop.test", userName: "anna", password: Self.secret)
        _ = try await client.confirm("s1", name: "auth.shop.test")
        _ = try await client.code("s1", code: "123456")
        _ = try await client.done("s1", signedIn: true)
        _ = try await client.cancel("s1")
        _ = try await client.password(site: "a1", password: Self.secret)
        _ = try await client.code(site: "a1", code: "654321")
        let left = try await client.forget(site: "a1")

        XCTAssertEqual(left, [])
        XCTAssertEqual(server.requests.map(\.path), [
            "/sites/look", "/sites/set-ups/s1/sign-in", "/sites/set-ups/s1/name", "/sites/set-ups/s1/code",
            "/sites/set-ups/s1/done", "/sites/set-ups/s1/cancel", "/sites/a1/password", "/sites/a1/code",
            "/sites/a1/forget",
        ])
        let bodies: [[String: Any]] = [
            ["address": "https://shop.test"],
            ["name": "login.shop.test", "userName": "anna", "password": Self.secret],
            ["name": "auth.shop.test"], ["code": "123456"], ["signedIn": true], [:],
            ["password": Self.secret], ["code": "654321"], [:],
        ]
        XCTAssertEqual(server.requests.map { $0.json as NSDictionary? }, bodies.map { $0 as NSDictionary? })
        XCTAssertEqual(Set(server.requests.map(\.method)), ["POST"])
        XCTAssertEqual(Set(server.requests.map { $0.headers["Content-Type"] ?? "" }), ["application/json"])
        XCTAssertEqual(Set(server.requests.map { $0.headers["Authorization"] ?? "" }), ["Bearer the-app-token"])
    }

    func testAnIdWithASlashStaysOnePart() async {
        server.on("POST /sites/a/b/forget", .json(200, #"{"sites": []}"#))

        _ = try? await client.forget(site: "a/b")

        XCTAssertEqual(server.requests.first?.rawPath, "/sites/a%2Fb/forget")
    }

    func testNothingIsSentToAHomeServerReachedOverPlainHTTP() async {
        server.on("POST /sites/set-ups/s1/sign-in", .json(200, #"{"next": "code"}"#))
        server.on("GET /sites", .json(200, Self.list))
        for address in ["http://127.0.0.1:7420", "http://marcel.example.org", "HTTP://marcel.example.org"] {
            let plain = BackendSites(address: URL(string: address)!, tokens: tokens, session: server.session)

            let signIn = await failure {
                try await plain.signIn("s1", name: "login.shop.test", userName: "anna", password: Self.secret)
            }
            let list = await failure { try await plain.sites() }

            XCTAssertEqual(signIn, .notHTTPS, address)
            XCTAssertEqual(list, .notHTTPS, address)
        }
        XCTAssertEqual(server.requests.count, 0, "nothing reached the server")
        XCTAssertEqual(SitesError.notHTTPS.sentence,
                       "Your family's Marcel is reached without https here, so no password is sent to it.")
    }

    func testARefusalSaysTheAppsOwnWordsForItsCode() async {
        server.on("POST /sites/look", .json(422, #"{"refused": "No sign-in page there.", "why": "no-sign-in-page"}"#))

        let error = await failure { try await self.client.look("https://shop.test") }

        XCTAssertEqual(error, .refused(why: "no-sign-in-page", sentence: "No sign-in page there."))
        XCTAssertEqual(error?.why, "no-sign-in-page")
        XCTAssertEqual(error?.sentence,
                       "No sign-in page was found there. Type the address of the sign-in page itself.")
    }

    func testEveryKnownCodeHasWordsOfItsOwnAndAnUnknownOneTheServersSentence() {
        let codes = ["not-https", "no-sign-in-page", "not-opened", "passkey-only", "robot-check", "refuses-browser",
                     "not-as-expected", "cannot-sign-in", "weak-password", "name-changed", "wrong-code", "wait",
                     "too-late", "adults-only", "app-only", "not-kept"]
        let words = codes.compactMap(SitesError.words)
        XCTAssertEqual(words.count, codes.count)
        XCTAssertEqual(Set(words).count, codes.count, "each code says something of its own")

        XCTAssertEqual(SitesError.refused(why: "new-one", sentence: "The server's own words.").sentence,
                       "The server's own words.")
        XCTAssertEqual(SitesError.refused(why: "new-one", sentence: "").sentence,
                       "Marcel's server could not take this (error 422).")
    }

    func testAChildIsRefusedAsAdultsOnly() async {
        server.on("GET /sites", .json(403, #"{"error": "Only for adults.", "why": "adults-only"}"#))
        let child = await failure { try await self.client.sites() }
        server.on("GET /sites", .json(403, #"{"error": "Not yours."}"#))
        let other = await failure { try await self.client.sites() }

        XCTAssertEqual(child, .adultsOnly)
        XCTAssertEqual(child?.sentence, "Only the adults of the family can add sites.")
        XCTAssertEqual(other, .error("Not yours."))
    }

    func testOutOfReachSignedOutAndUnreadable() async {
        server.on("GET /sites", .json(503, #"{"error": "The connection service is not answering."}"#))
        let down = await failure { try await self.client.sites() }
        server.on("GET /sites", .offline)
        let offline = await failure { try await self.client.sites() }
        server.on("GET /sites", .tunnel(502))
        let tunnel = await failure { try await self.client.sites() }
        server.on("GET /sites", .json(401, #"{"detail": "unknown or missing app token"}"#))
        let signedOut = await failure { try await self.client.sites() }
        server.on("GET /sites", .status(200, "<html>"))
        let unreadable = await failure { try await self.client.sites() }

        XCTAssertEqual([down, offline, tunnel], [.outOfReach, .outOfReach, .outOfReach])
        XCTAssertEqual(signedOut, .signedOut)
        XCTAssertEqual(unreadable, .unexpected(200))
    }

    func testWithoutATokenNothingIsSent() async {
        try? tokens.delete()

        let error = await failure { try await self.client.sites() }

        XCTAssertEqual(error, .signedOut)
        XCTAssertEqual(server.requests.count, 0)
    }

    /// The password is in the one request's body, and in nothing the client keeps or writes down.
    func testThePasswordIsInTheRequestOnlyAndNeverInAStoredValue() async throws {
        server.on("POST /sites/set-ups/s1/sign-in", .json(422, #"{"refused": "Too weak.", "why": "weak-password"}"#))

        let error = await failure {
            try await self.client.signIn("s1", name: "login.shop.test", userName: "anna", password: Self.secret)
        }

        XCTAssertEqual(error?.why, "weak-password")
        XCTAssertFalse("\(String(describing: error))".contains(Self.secret), "the error holds the password")
        XCTAssertFalse(String(reflecting: client!).contains(Self.secret), "the client holds the password")
        let stored = UserDefaults.standard.dictionaryRepresentation().values.map { "\($0)" }
        XCTAssertFalse(stored.contains { $0.contains(Self.secret) }, "a stored setting holds the password")
        XCTAssertNil(URLCache.shared.cachedResponse(for: URLRequest(url: URL(string: "https://marcel.example.org/sites/set-ups/s1/sign-in")!)))
    }

    func testTheSitesCodeWritesNothingToALog() throws {
        let sources = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appending(path: "Sources/MarcelCore")
        for name in ["Site.swift", "SitesClient.swift"] {
            let text = try String(contentsOf: sources.appending(path: name), encoding: .utf8)
            for logging in ["print(", "NSLog", "os_log", "Logger(", "dump(", "debugPrint(", "UserDefaults", "kSec",
                            "SecItem"] {
                XCTAssertFalse(text.contains(logging), "\(name) uses \(logging)")
            }
        }
    }
}
