import Foundation
import Security
import XCTest

@testable import MarcelCore

/// The app's link to the home server holds up (MAR-205): nothing goes to a disk cache, an unreadable Keychain does not
/// unpair the phone, the tunnel's error pages count as out of reach, and unsent messages stay with the member who wrote
/// them.
final class LinkHoldsUpTests: XCTestCase {
    private let address = URL(string: "https://marcel.example.org")!
    private var defaults: UserDefaults!
    private var suite: String!

    override func setUp() {
        suite = "marcel.tests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
    }

    // MARK: No cache on disk

    private func assertKeepsNothingOnDisk(_ session: URLSession, _ who: String, line: UInt = #line) {
        XCTAssertFalse(session === URLSession.shared, "\(who) uses the shared session", line: line)
        XCTAssertEqual(session.configuration.urlCache?.diskCapacity ?? 0, 0, "\(who) caches on disk", line: line)
        XCTAssertNil(session.configuration.urlCache?.cachedResponse(for: URLRequest(url: address)), who, line: line)
    }

    func testEveryClientUsesASessionWithoutACacheOnDisk() {
        let pairing = Pairing(service: BackendPairingService(), tokens: MemoryTokens(),
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))
        let backend = PairedBackend(address: address)

        assertKeepsNothingOnDisk(BackendPairingService().session, "pairing")
        assertKeepsNothingOnDisk(BackendTransport(address: address, tokens: MemoryTokens()).session, "the conversation")
        assertKeepsNothingOnDisk(pairing.transport(for: backend).session, "the conversation, made by pairing")
        assertKeepsNothingOnDisk(pairing.connections(for: backend).session, "connections")
        assertKeepsNothingOnDisk(pairing.assistant(for: backend).session, "the assistant")
        assertKeepsNothingOnDisk(pairing.push(for: backend).session, "push")
        assertKeepsNothingOnDisk(BackendDisconnect(address: address).session, "disconnecting")
    }

    // MARK: The Keychain

    func testAKeychainThatCannotBeReadDoesNotUnpairThePhone() async throws {
        let backends = UserDefaultsPairedBackendStore(defaults: defaults)
        try await Pairing(service: FakePairingService(), tokens: MemoryTokens(), backends: backends)
            .pair("https://marcel.example.org/pair#the-code")

        let locked = Pairing(service: FakePairingService(), tokens: UnreadableTokens(), backends: backends)

        XCTAssertEqual(locked.backend?.address, address)
    }

    func testTheOtherClientsTakeAnUnreadableKeychainAsOutOfReachNotAsSignedOut() async {
        let server = StubServer()
        let connections = BackendConnections(address: address, tokens: UnreadableTokens(), session: server.session)
        let assistant = BackendAssistant(address: address, tokens: UnreadableTokens(), session: server.session)

        var errors: [String] = []
        do { _ = try await connections.connections() } catch { errors.append("\(error)") }
        do { try await assistant.introduce() } catch { errors.append("\(error)") }

        XCTAssertEqual(errors, ["\(ConnectionsError.outOfReach)", "\(AssistantError.outOfReach)"])
        XCTAssertTrue(server.requests.isEmpty)
    }

    // MARK: The tunnel

    func testEveryClientTakesTheTunnelsErrorPageAsOutOfReach() async throws {
        let server = StubServer()
        let tokens = MemoryTokens()
        try tokens.save("t")
        server.on("POST /pair", .tunnel(530))
        server.on("GET /connections", .tunnel(502))
        server.on("POST /assistant/introduction", .tunnel(524))

        var errors: [String] = []
        do { _ = try await BackendPairingService(session: server.session).answer(for: PairingLink("https://marcel.example.org/pair#c")) } catch {
            errors.append("\(error)")
        }
        do { _ = try await BackendConnections(address: address, tokens: tokens, session: server.session).connections() } catch {
            errors.append("\(error)")
        }
        do { try await BackendAssistant(address: address, tokens: tokens, session: server.session).introduce() } catch {
            errors.append("\(error)")
        }

        XCTAssertEqual(errors, ["\(PairingError.unreachable)", "\(ConnectionsError.outOfReach)",
                                "\(AssistantError.outOfReach)"])
    }

    func testTheListChangesTakeAnUnreadableKeychainAndTheTunnelAsOutOfReach() async throws {
        let changes: [EntryChange] = [.add(name: "Work", value: "https://example.org/a.ics"),
                                      .rename(entry: "work", name: "Office"), .remove(entry: "work")]
        let server = StubServer()
        server.on("POST /connections/ics_calendar/lists/calendars/entries", .tunnel(530))
        server.on("POST /connections/ics_calendar/lists/calendars/entries/work/rename", .tunnel(502))
        server.on("POST /connections/ics_calendar/lists/calendars/entries/work/remove", .tunnel(524))
        let tokens = MemoryTokens()
        try tokens.save("t")

        for (source, label) in [(UnreadableTokens() as any TokenSource, "Keychain"), (tokens, "tunnel")] {
            let connections = BackendConnections(address: address, tokens: source, session: server.session)
            for change in changes {
                do {
                    _ = try await connections.change("ics_calendar", list: "calendars", change)
                    XCTFail("\(label) \(change): no error")
                } catch {
                    XCTAssertEqual(error as? ConnectionsError, .outOfReach, "\(label) \(change)")
                }
            }
        }
        XCTAssertEqual(server.requests.count, 3, "an unreadable Keychain sends nothing")
    }

    func testOnlyTheTunnelsStatusesCountAndMarcelAgentsOwn503IsItself() {
        func answer(_ status: Int, _ type: String) -> URLResponse {
            HTTPURLResponse(url: address, statusCode: status, httpVersion: "HTTP/1.1",
                            headerFields: ["Content-Type": type])!
        }
        for status in [502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 527, 528, 529, 530] {
            XCTAssertTrue(HomeServer.outOfReach(answer(status, "text/html")), "\(status)")
        }
        for status in [200, 401, 404, 409, 422, 500, 501, 505, 519, 531] {
            XCTAssertFalse(HomeServer.outOfReach(answer(status, "text/html")), "\(status)")
        }
        XCTAssertFalse(HomeServer.outOfReach(answer(503, "application/json")), "marcel-agent's own")
        XCTAssertTrue(HomeServer.outOfReach(answer(502, "application/json")))
    }

    // MARK: Whose unsent messages

    func testPairingRemembersTheMember() async throws {
        let server = StubServer()
        server.on("POST /pair", .status(200, #"{"token": "t", "member": {"id": "ben", "name": "Ben"}}"#))
        let pairing = Pairing(service: BackendPairingService(session: server.session), tokens: MemoryTokens(),
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))

        let backend = try await pairing.pair("https://marcel.example.org/pair#c")

        XCTAssertEqual(backend.member, "ben")
        XCTAssertEqual(pairing.backend?.owner, UnsentOwner(address: address, member: "ben"))
    }

    func testOnlyTheSameMemberAtTheSameHomeServerKeepsTheirUnsentMessages() {
        let ben = UnsentOwner(address: address, member: "ben")
        let words = UnsentMessage(id: "1", text: "Mine", reason: "r", owner: ben)
        let store = MemoryUnsentStore([words])

        store.keep(onlyOf: ben)
        XCTAssertEqual(store.load(), [words], "the same member")

        store.keep(onlyOf: UnsentOwner(address: URL(string: "https://other.example.org")!, member: "ben"))
        XCTAssertEqual(store.load(), [], "the same id at another home server is someone else")

        for other in [UnsentOwner(address: address, member: "ann"), UnsentOwner(address: address, member: nil)] {
            store.save([words])
            store.keep(onlyOf: other)
            XCTAssertEqual(store.load(), [], "\(other)")
        }

        store.save([UnsentMessage(id: "2", text: "Whose?", reason: "r")])
        store.keep(onlyOf: ben)
        XCTAssertEqual(store.load(), [], "nobody knows who wrote it")
    }

    func testAMembersStoreMarksWhatItSavesAndGivesOnlyTheirs() {
        let (ben, ann) = (UnsentOwner(address: address, member: "ben"), UnsentOwner(address: address, member: "ann"))
        let shared = MemoryUnsentStore([UnsentMessage(id: "a", text: "Ann's", reason: "r", owner: ann),
                                        UnsentMessage(id: "old", text: "From before", reason: "r")])
        let bens = OwnedUnsentStore(shared, owner: ben)

        XCTAssertEqual(bens.load().map(\.id), ["old"], "one from before marking is the paired member's")
        bens.save([UnsentMessage(id: "b", text: "Ben's", reason: "r")])

        XCTAssertEqual(shared.load().map(\.owner), [ben])
        XCTAssertEqual(OwnedUnsentStore(shared, owner: ann).load(), [])
    }

    // MARK: The daily limit

    func testTheBackendSaysWhenTheDailyLimitStartsOver() {
        let line = #"data: {"type":"RUN_ERROR","message":"Today's limit.","code":"daily_limit","tryAgainAt":"2026-12-28T23:00:00Z"}"#
        var reply = Reply()
        reply.apply(AGUIEvent(line: line)!)

        XCTAssertEqual(reply.outcome, .failed(message: "Today's limit.", code: "daily_limit"))
        XCTAssertEqual(reply.tryAgainAt, Date(timeIntervalSince1970: 1_798_498_800))
    }

    func testAMessageAtTheDailyLimitCanBeSentAgainFromTheNewDayOn() {
        let midnight = Date(timeIntervalSince1970: 1_798_498_800)
        var message = UnsentMessage(text: "Hi", reason: "Today's limit.", code: "daily_limit", tryAgainAt: midnight)

        XCTAssertFalse(message.liftLimit(at: midnight.addingTimeInterval(-1)))
        XCTAssertFalse(message.canTryAgain)
        XCTAssertTrue(message.liftLimit(at: midnight))
        XCTAssertTrue(message.canTryAgain)
        XCTAssertEqual(message.reason, "Today's limit.", "what happened stays")

        var older = UnsentMessage(text: "Hi", reason: "Today's limit.", code: "daily_limit")
        XCTAssertTrue(older.liftLimit(at: midnight), "kept by a version that knew no time: the backend says again")
        var other = UnsentMessage(text: "Hi", reason: "Failed.", code: "failed")
        XCTAssertFalse(other.liftLimit(at: midnight))
    }
}
