import Foundation
import XCTest

@testable import MarcelCore

/// A token only ever goes to the home server it was made for (MAR-118): what was made for one pairing sends nothing
/// once the phone is disconnected, nor after it is paired again.
final class TokenGoesHomeTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var backends: MemoryBackends!

    override func setUp() {
        (server, tokens, backends) = (StubServer(), MemoryTokens(), MemoryBackends())
        server.on("PUT /push", .status(204))
    }

    /// Pairs with the server called `host`, which gives the token "token-of-<host>" unless told otherwise.
    private func pair(_ host: String, token: String? = nil) async throws -> PairedBackend {
        try await pairing(token ?? "token-of-\(host)").pair("https://\(host)/pair#code")
    }

    private func pairing(_ token: String = "") -> Pairing {
        Pairing(service: FakePairingService(token: token), tokens: tokens, backends: backends)
    }

    private func push(_ backend: PairedBackend) -> BackendPush {
        pairing().push(for: backend, session: server.session)
    }

    /// Every request the app makes with its token, as made for this pairing.
    private func requests(_ backend: PairedBackend) -> [(name: String, make: () async throws -> Void)] {
        let session = server.session
        let chat = pairing().transport(for: backend, session: session, retryDelays: [.zero])
        let connections = pairing().connections(for: backend, session: session)
        let assistant = pairing().assistant(for: backend, session: session)
        let push = push(backend)
        return [
            ("GET /conversation", { _ = try await chat.conversation() }),
            ("GET /conversation", { _ = try await chat.has(["1"]) }),
            ("POST /agent", { for try await _ in chat.send("Hi", id: "1", earlier: []) {} }),
            ("GET /agent", { for try await _ in chat.follow() {} }),
            ("POST /agent/seen", { await chat.seen("1") }),
            ("GET /connections", { _ = try await connections.connections() }),
            ("POST /connections/media/sign-in", { _ = try await connections.signIn("media", values: [:]) }),
            ("POST /connections/media/switch-off", { _ = try await connections.switchOff("media", forget: true) }),
            ("PATCH /assistant", { _ = try await assistant.change(AssistantChange(name: "Juno")) }),
            ("PUT /push", { try await push.give(Data([0x01]), sandbox: true) }),
        ]
    }

    /// What was sent, as "<method> <path>", with the server it went to and the token it carried.
    private var sent: [[String]] {
        server.requests.map { ["\($0.method) \($0.path)", $0.host ?? "", $0.headers["Authorization"] ?? ""] }
    }

    func testEveryRequestGoesToItsOwnServerWithItsOwnToken() async throws {
        for (name, make) in requests(try await pair("old.example")) {
            let before = sent.count
            try? await make()
            XCTAssertEqual(sent.dropFirst(before).first, [name, "old.example", "Bearer token-of-old.example"])
        }
    }

    func testAfterDisconnectingNothingIsSent() async throws {
        let old = requests(try await pair("old.example"))
        pairing().forget()

        for (_, make) in old { try? await make() }

        XCTAssertEqual(sent, [])
    }

    func testAfterPairingWithAnotherServerNothingIsSentToTheOldOne() async throws {
        let old = requests(try await pair("old.example"))
        pairing().forget()
        _ = try await pair("new.example")

        for (_, make) in old { try? await make() }

        XCTAssertEqual(sent, [])
    }

    /// The same home server, perhaps for another member: what was made for the one before does not speak for them.
    func testAfterPairingWithTheSameServerAgainOnlyTheNewPairingSpeaks() async throws {
        let old = requests(try await pair("home.example", token: "first"))
        pairing().forget()
        let new = push(try await pair("home.example", token: "second"))

        for (_, make) in old { try? await make() }
        XCTAssertEqual(sent, [])

        try await new.give(Data([0x01]), sandbox: true)
        XCTAssertEqual(sent, [["PUT /push", "home.example", "Bearer second"]])
    }

    /// Apple's answer comes once both pairings have asked for it.
    func testALateNotificationAddressGoesToTheNewServerOnly() async throws {
        let old = push(try await pair("old.example"))
        pairing().forget()
        let new = push(try await pair("new.example"))

        try? await old.give(Data([0x01]), sandbox: true)
        try await new.give(Data([0x01]), sandbox: true)

        XCTAssertEqual(sent, [["PUT /push", "new.example", "Bearer token-of-new.example"]])
    }

    /// Paired again without disconnecting, and the new address could not be kept: the old one must not stay behind with
    /// the new token.
    func testAPairingThatCouldNotBeKeptLeavesNoServerWithAnothersToken() async throws {
        let old = requests(try await pair("old.example"))
        backends.failSave = true
        do {
            _ = try await pair("new.example")
            XCTFail("it was kept")
        } catch {}

        for (_, make) in old { try? await make() }

        XCTAssertEqual(sent, [])
        XCTAssertNil(pairing().backend)
    }

    /// The connection breaks in the middle of a turn, and the phone is another server's before the next try.
    func testATurnIsNotFetchedAgainOnceThePhoneIsPairedElsewhere() async throws {
        let old = pairing().transport(for: try await pair("old.example"), session: server.session, retryDelays: [.zero])
        server.on("POST /agent") { [tokens, backends] _ in
            try? tokens!.save("token-of-new.example")
            try? backends!.save(PairedBackend(address: URL(string: "https://new.example")!, pairedAt: Date()))
            return .offline
        }

        do { for try await _ in old.send("Hi", id: "1", earlier: []) {} } catch {}

        XCTAssertEqual(sent, [["POST /agent", "old.example", "Bearer token-of-old.example"]])
    }

    /// The new pairing comes exactly between the two things that are looked at.
    func testAPairingThatComesWhileTheTokenIsReadDoesNotGiveItsTokenAway() async throws {
        let old = try await pair("old.example")
        let source = Pairing(service: FakePairingService(), tokens: tokens,
                             backends: BackendsThatChange(now: old) { [tokens] in
                                 try? tokens!.save("token-of-new.example")
                             }).tokens(for: old)

        XCTAssertNotEqual(try source.token(), "token-of-new.example")
    }

    func testTheOldAddressIsGoneBeforeTheNewTokenIsKept() async throws {
        _ = try await pair("old.example")
        let watching = TokensThatLook { [backends] in backends!.load() }

        _ = try await Pairing(service: FakePairingService(), tokens: watching, backends: backends)
            .pair("https://new.example/pair#code")

        XCTAssertEqual(watching.looked, [nil])
    }

    func testATokenTheKeychainWillNotDeleteIsSentNowhere() async throws {
        let old = requests(try await pair("old.example"))
        tokens.failDelete = true
        pairing().forget()
        XCTAssertNotNil(tokens.value)

        for (_, make) in old { try? await make() }

        XCTAssertEqual(sent, [])
    }

    /// Pairings kept before their time was recorded are told apart by their address.
    func testWithoutATimeOfPairingTheAddressTellsThemApart() throws {
        let old = PairedBackend(address: URL(string: "https://old.example")!)
        try tokens.save("token-of-new.example")
        try backends.save(PairedBackend(address: URL(string: "https://new.example")!))

        XCTAssertNil(try pairing().tokens(for: old).token())
        XCTAssertEqual(try pairing().tokens(for: XCTUnwrap(backends.load())).token(), "token-of-new.example")
    }

    /// The assistant's name is kept with the pairing and changes; after a restart it is still the same pairing.
    func testAChangedAssistantAndARestartLeaveThePairingAsItWas() async throws {
        let before = push(try await pair("home.example"))
        pairing().remember(Assistant(name: "Juno"))
        let restarted = push(try XCTUnwrap(pairing().backend))

        try await before.give(Data([0x01]), sandbox: true)
        try await restarted.give(Data([0x01]), sandbox: true)

        XCTAssertEqual(sent.count, 2)
    }
}

/// Gives the pairing as it is now; a new one comes right after.
private struct BackendsThatChange: PairedBackendStore {
    let now: PairedBackend
    let then: @Sendable () -> Void

    init(now: PairedBackend, then: @escaping @Sendable () -> Void) { (self.now, self.then) = (now, then) }

    func load() -> PairedBackend? {
        defer { then() }
        return now
    }
    func save(_ backend: PairedBackend) throws {}
    func clear() {}
}

/// Remembers which pairing was kept at the moment a token was saved.
private final class TokensThatLook: TokenStore, @unchecked Sendable {
    private let look: () -> PairedBackend?
    private(set) var looked: [PairedBackend?] = []

    init(look: @escaping () -> PairedBackend?) { self.look = look }

    func token() throws -> String? { nil }
    func save(_ token: String) throws { looked.append(look()) }
    func delete() throws {}
}
