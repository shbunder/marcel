import Foundation
import XCTest

@testable import MarcelCore

/// The member's connections, as marcel-agent relays them from the family's service (`GET /connections`), read
/// tolerantly: a connection the app does not fully understand is still read, never a reason to fail the list.
final class ConnectionDecodingTests: XCTestCase {
    private func example() throws -> [Connection] {
        let data = try Data(contentsOf: ReplyTests.fixtures.appending(path: "connections.json"))
        return try Connection.list(from: data)
    }

    private func list(_ json: String) throws -> [Connection] {
        try Connection.list(from: Data(json.utf8))
    }

    func testTheExampleServicesRealAnswerIsReadWhole() throws {
        let connections = try example()

        XCTAssertEqual(connections.map(\.id), ["media", "vault"])
        let media = connections[0]
        XCTAssertEqual(media.name, "Media")
        XCTAssertEqual(media.description, "Films and series: look one up, ask for one")
        XCTAssertEqual(media.audience, "everyone")
        XCTAssertEqual(media.icon, "film")
        XCTAssertEqual(media.state, .on)
        XCTAssertNil(media.stopped)
        XCTAssertEqual(media.reads, [.init(tool: "media_search",
                                           summary: "I look up which films and series are here or on their way")])
        XCTAssertEqual(media.writes, [.init(tool: "media_request",
                                            summary: "I ask for a film or series to be added for the family")])
        XCTAssertEqual(media.signIn.kind, .none)
        XCTAssertEqual(media.signIn.fields, [])
        XCTAssertTrue(media.isUnderstood)

        let vault = connections[1]
        XCTAssertEqual(vault.icon, "lock")
        XCTAssertEqual(vault.state, .off)
        XCTAssertEqual(vault.signIn.kind, .form)
        XCTAssertEqual(vault.signIn.fields, [
            Connection.Field(name: "username", label: "Username", help: "The name you use at the vault",
                             example: "name@vault.example", link: nil, secret: false, per: .member),
            Connection.Field(name: "password", label: "App password",
                             help: "Not your own password: an app password made for Marcel", example: nil,
                             link: URL(string: "https://vault.example/app-passwords"), secret: true, per: .member),
        ])
    }

    func testEveryKnownStateAndKindIsRead() throws {
        let states = ["on", "off", "stopped", "waiting-for-owner", "owner-only", "not-for-children"]
        let json = states.map { #"{"id": "c", "name": "C", "state": "\#($0)", "signIn": {"kind": "oauth"}}"# }
        let read = try list(#"{"connections": [\#(json.joined(separator: ","))]}"#)

        XCTAssertEqual(read.map(\.state), [.on, .off, .stopped, .waitingForOwner, .ownerOnly, .notForChildren])
        XCTAssertEqual(Set(read.map(\.signIn.kind)), [.oauth])
    }

    func testAStoppedConnectionCarriesWhenAndWhy() throws {
        let read = try list(#"""
            {"connections": [
              {"id": "a", "name": "A", "state": "stopped", "signIn": {"kind": "none"},
               "stopped": {"at": "2026-12-14T09:30:00+00:00", "reason": "the password was refused"}},
              {"id": "b", "name": "B", "state": "stopped", "signIn": {"kind": "none"},
               "stopped": {"at": "2026-12-12T08:00:00.123456+00:00", "reason": "gone"}},
              {"id": "c", "name": "C", "state": "stopped", "signIn": {"kind": "none"},
               "stopped": {"at": "last tuesday"}}
            ]}
            """#)

        XCTAssertEqual(read[0].stopped, Connection.Stop(at: Date(timeIntervalSince1970: 1_797_240_600),
                                                         reason: "the password was refused"))
        XCTAssertEqual(read[1].stopped?.at?.timeIntervalSince1970 ?? 0, 1_797_062_400.123, accuracy: 0.001)
        XCTAssertEqual(read[2].stopped, Connection.Stop(at: nil, reason: ""))
    }

    func testAStateAndASignInKindThisVersionDoesNotKnowAreReadAndMarkedNotUnderstood() throws {
        let read = try list(#"""
            {"connections": [
              {"id": "a", "name": "A", "state": "paused", "signIn": {"kind": "none"}},
              {"id": "b", "name": "B", "state": "off", "signIn": {"kind": "passkey"}},
              {"id": "c", "name": "C", "state": "off",
               "signIn": {"kind": "form", "fields": [{"name": "x", "label": "X", "per": "household"}]}},
              {"id": "d", "name": "D", "state": "off", "signIn": {"kind": "form", "fields": []}}
            ]}
            """#)

        XCTAssertEqual(read.map(\.state), [.unknown("paused"), .off, .off, .off])
        XCTAssertEqual(read[1].signIn.kind, .unknown("passkey"))
        XCTAssertEqual(read[2].signIn.fields.first?.per, .unknown("household"))
        XCTAssertEqual(read.map(\.isUnderstood), [false, false, false, true])
    }

    func testMissingOptionalPartsAreFilledInAndAMissingSignInIsNotGuessed() throws {
        let read = try list(#"{"connections": [{"id": "bare", "state": "on"}]}"#)

        let bare = try XCTUnwrap(read.first)
        XCTAssertEqual(bare.name, "bare")
        XCTAssertEqual(bare.description, "")
        XCTAssertNil(bare.icon)
        XCTAssertEqual(bare.reads, [])
        XCTAssertEqual(bare.writes, [])
        XCTAssertNil(bare.stopped)
        XCTAssertEqual(bare.signIn.kind, .unknown(""))
        XCTAssertFalse(bare.isUnderstood)
    }

    func testAFieldWithMissingOrUnreadablePartsIsReadSafely() throws {
        let read = try list(#"""
            {"connections": [{"id": "a", "name": "A", "state": "off", "signIn": {"kind": "form", "fields": [
              {"name": "code", "label": "Code"},
              {"name": "pin", "label": "PIN", "secret": "yes", "link": "not a link at all", "help": 7}
            ]}}]}
            """#)

        let fields = try XCTUnwrap(read.first?.signIn.fields)
        XCTAssertEqual(fields[0], Connection.Field(name: "code", label: "Code", help: "", example: nil, link: nil,
                                                   secret: false, per: .member))
        // A secret flag the app cannot read is taken as secret: dots never do harm, plain text might.
        XCTAssertTrue(fields[1].secret)
        XCTAssertNil(fields[1].link)
        XCTAssertEqual(fields[1].help, "")
    }

    func testAnEntryWithoutAnIdIsLeftOutAndTheRestStillShows() throws {
        let read = try list(#"{"connections": [{"name": "No id"}, 42, {"id": "ok", "name": "OK", "state": "on"}]}"#)

        XCTAssertEqual(read.map(\.id), ["ok"])
    }

    func testAnAnswerThatIsNotAListOfConnectionsIsAnError() {
        XCTAssertThrowsError(try list(#"{"something": "else"}"#))
        XCTAssertThrowsError(try list("not json"))
    }
}

/// The three requests, against a pretend marcel-agent: what is sent, with the phone's token, and how each answer
/// reaches the screens.
final class BackendConnectionsTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var client: BackendConnections!

    private static let vault = """
        {"id": "vault", "name": "Vault", "description": "A pretend vault", "for": "adults", "icon": "lock",
         "state": "on", "stopped": null, "reads": [], "writes": [],
         "signIn": {"kind": "form", "fields": [{"name": "password", "label": "App password", "help": "",
           "example": null, "link": null, "secret": true, "per": "member"}]}}
        """

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        client = BackendConnections(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                                    session: server.session)
    }

    private func failure(_ work: () async throws -> Any) async -> ConnectionsError? {
        do {
            _ = try await work()
            return nil
        } catch {
            return error as? ConnectionsError
        }
    }

    func testTheListIsAskedForWithThePhonesToken() async throws {
        let fixture = try String(contentsOf: ReplyTests.fixtures.appending(path: "connections.json"), encoding: .utf8)
        server.on("GET /connections", .status(200, fixture))

        let connections = try await client.connections()

        XCTAssertEqual(connections.map(\.id), ["media", "vault"])
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.method, "GET")
        XCTAssertEqual(request.path, "/connections")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Accept-Language"], "en", "the connection screens come in the app's language")
    }

    func testAnEmptyListIsNoConnections() async throws {
        server.on("GET /connections", .status(200, #"{"connections": []}"#))

        let connections = try await client.connections()

        XCTAssertEqual(connections, [])
    }

    func testSigningInSendsExactlyTheValuesToTheConnectionWithTheToken() async throws {
        server.on("POST /connections/vault/sign-in", .status(200, #"{"connection": \#(Self.vault)}"#))

        let connection = try await client.signIn("vault", values: ["username": "ben", "password": "open sesame"])

        XCTAssertEqual(connection.id, "vault")
        XCTAssertEqual(connection.state, .on)
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.method, "POST")
        XCTAssertEqual(request.path, "/connections/vault/sign-in")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Accept-Language"], "en")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.json as NSDictionary?,
                       ["values": ["username": "ben", "password": "open sesame"]] as NSDictionary)
    }

    func testARefusedSignInGivesTheServicesSentence() async {
        server.on("POST /connections/vault/sign-in", .status(422, #"{"refused": "the vault did not accept that"}"#))

        let error = await failure { try await self.client.signIn("vault", values: ["password": "wrong"]) }

        XCTAssertEqual(error, .refused("the vault did not accept that"))
    }

    func testOtherRefusalsGiveTheirErrorSentence() async {
        for status in [400, 403, 404] {
            server.on("POST /connections/vault/sign-in", .status(status, #"{"error": "Not this one (\#(status))"}"#))

            let error = await failure { try await self.client.signIn("vault", values: [:]) }

            XCTAssertEqual(error, .error("Not this one (\(status))"), "status \(status)")
        }
    }

    func testAServiceThatIsDownOrNoNetworkIsOutOfReach() async {
        server.on("GET /connections", .status(503, #"{"error": "The connection service is not answering."}"#))
        let down = await failure { try await self.client.connections() }
        server.on("GET /connections", .offline)
        let offline = await failure { try await self.client.connections() }

        XCTAssertEqual(down, .outOfReach)
        XCTAssertEqual(offline, .outOfReach)
    }

    func testAPhoneTheBackendNoLongerKnowsIsSignedOut() async {
        server.on("GET /connections", .status(401, #"{"detail": "unknown or missing app token"}"#))
        let error = await failure { try await self.client.connections() }
        XCTAssertEqual(error, .signedOut)
    }

    func testAnAnswerThatCannotBeReadSaysSo() async {
        server.on("GET /connections", .status(200, "<html>"))
        let unreadable = await failure { try await self.client.connections() }
        server.on("GET /connections", .status(500, "oops"))
        let strange = await failure { try await self.client.connections() }

        XCTAssertEqual(unreadable, .unexpected(200))
        XCTAssertEqual(strange, .unexpected(500))
    }

    func testSwitchingOffSendsAnEmptyBodyOrForgetTrue() async throws {
        server.on("POST /connections/vault/switch-off", .status(200, #"{"connection": \#(Self.vault)}"#))

        _ = try await client.switchOff("vault", forget: false)
        _ = try await client.switchOff("vault", forget: true)

        let bodies = server.requests.map { $0.json as NSDictionary? }
        XCTAssertEqual(bodies, [[:] as NSDictionary, ["forget": true] as NSDictionary])
        XCTAssertEqual(server.requests.map(\.headers["Authorization"]), ["Bearer the-app-token", "Bearer the-app-token"])
        XCTAssertEqual(server.requests.map(\.path), ["/connections/vault/switch-off", "/connections/vault/switch-off"])
    }

    func testAnIdWithASlashStaysOneConnection() async throws {
        server.on("POST /connections/a/b/switch-off", .status(200, #"{"connection": \#(Self.vault)}"#))

        _ = try? await client.switchOff("a/b", forget: false)

        XCTAssertEqual(server.requests.first?.rawPath, "/connections/a%2Fb/switch-off")
    }

    func testWithoutATokenNothingIsSent() async {
        try? tokens.delete()

        let error = await failure { try await self.client.connections() }

        XCTAssertEqual(error, .signedOut)
        XCTAssertEqual(server.requests.count, 0)
    }

    func testTheSentencesThePeopleRead() {
        XCTAssertEqual(ConnectionsError.outOfReach.sentence,
                       "Your family's Marcel at home is out of reach. Try again in a moment.")
        XCTAssertEqual(ConnectionsError.error("No such connection.").sentence, "No such connection.")
        XCTAssertEqual(ConnectionsError.refused("Nope").sentence, "Nope")
        XCTAssertEqual(ConnectionsError.unexpected(500).sentence, "Marcel's server could not take this (error 500).")
        XCTAssertEqual(ConnectionsError.signedOut.sentence,
                       "This phone is no longer connected to Marcel. Ask for a new link to connect it again.")
    }
}
