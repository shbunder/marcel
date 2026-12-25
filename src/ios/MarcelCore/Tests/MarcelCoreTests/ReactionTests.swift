import Foundation
import XCTest

@testable import MarcelCore

/// The member's reaction on Marcel's message (MAR-244): read from the backend with the message, sent to it, and kept in
/// the phone's copy so it shows again after a restart.
final class ReactionTests: XCTestCase {
    private var server: StubServer!
    private var transport: BackendTransport!
    private var folder: URL!
    private let paired = PairedBackend(address: URL(string: "https://marcel.example.org")!,
                                       pairedAt: Date(timeIntervalSince1970: 1_000))

    override func setUp() {
        server = StubServer()
        let tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        transport = BackendTransport(address: paired.address, tokens: tokens, session: server.session,
                                     retryDelays: [.zero])
        folder = FileManager.default.temporaryDirectory.appending(path: "marcel-reaction-\(UUID().uuidString)")
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    private let page = """
    {"messages": [
      {"id": "msg-1", "role": "user", "content": "Book the dentist"},
      {"id": "e1.0", "role": "assistant", "content": "Booked for Tuesday."},
      {"id": "msg-2", "role": "user", "content": "Thanks"},
      {"id": "e2.0", "role": "assistant", "content": "You're welcome."}
    ], "times": {}, "running": false, "older": null, "reactions": {"e1.0": "🙏", "msg-2": "👍"}}
    """

    // MARK: Read with the message

    func testTheReactionComesWithMarcelsMessage() throws {
        let rows = try ConversationHistory.messages(from: Data(page.utf8))

        XCTAssertEqual(rows.map(\.reaction), [nil, "🙏", nil, nil], "only on Marcel's messages, only where there is one")
    }

    func testABackendFromBeforeReactionsGivesNone() throws {
        let older = page.replacingOccurrences(of: #", "reactions": {"e1.0": "🙏", "msg-2": "👍"}"#, with: "")

        let rows = try ConversationHistory.messages(from: Data(older.utf8))

        XCTAssertEqual(rows.count, 4)
        XCTAssertTrue(rows.allSatisfy { $0.reaction == nil })
    }

    func testAnOlderPageCarriesItsReactionsToo() throws {
        let earlier = try ConversationHistory.earlier(from: Data(page.utf8))

        XCTAssertEqual(earlier.messages[1].reaction, "🙏")
    }

    // MARK: Sent to the backend

    func testAReactionIsPutOnTheMessage() async throws {
        server.on("PUT /conversation/reactions/e1.0", .status(204))

        try await transport.react(to: "e1.0", with: "❤️")

        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual("\(request.method) \(request.path)", "PUT /conversation/reactions/e1.0")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.json as? [String: String], ["emoji": "❤️"])
    }

    func testTakingItAwayDeletesIt() async throws {
        server.on("DELETE /conversation/reactions/e1.0", .status(204))

        try await transport.react(to: "e1.0", with: nil)

        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual("\(request.method) \(request.path)", "DELETE /conversation/reactions/e1.0")
        XCTAssertNil(request.body.flatMap { $0.isEmpty ? nil : $0 })
    }

    func testAReactionOnAMessageTheBackendDoesNotKnowIsRefused() async {
        server.on("PUT /conversation/reactions/gone.0", .status(404, #"{"detail": "There is no message of Marcel's with that id."}"#))

        await XCTAssertThrowsErrorAsync(try await transport.react(to: "gone.0", with: "👍")) {
            XCTAssertEqual($0 as? TransportError, .refused(404))
        }
    }

    func testAReactionWhileOfflineSaysSo() async {
        server.on("PUT /conversation/reactions/e1.0", .offline)

        await XCTAssertThrowsErrorAsync(try await transport.react(to: "e1.0", with: "👍")) {
            XCTAssertEqual($0 as? TransportError, .unreachable)
        }
    }

    func testAReactionFromAPhoneTheBackendNoLongerKnowsIsSignedOut() async {
        server.on("PUT /conversation/reactions/e1.0", .status(401))

        await XCTAssertThrowsErrorAsync(try await transport.react(to: "e1.0", with: "👍")) {
            XCTAssertEqual($0 as? TransportError, .signedOut)
        }
    }

    // MARK: Kept on the phone

    private func phone() -> KeepingTransport {
        KeepingTransport(transport, copy: ConversationCopyFile(folder: folder, paired: paired))
    }

    func testAReactionStillShowsAfterARestart() async throws {
        server.on("GET /conversation", .status(200, page))
        server.on("PUT /conversation/reactions/e2.0", .status(204))
        let first = phone()
        _ = try await first.conversation()
        await first.settled()

        try await first.react(to: "e2.0", with: "😂")

        // The app opens again, with the backend out of reach.
        let held = try XCTUnwrap(phone().held())
        XCTAssertEqual(held.messages.first { $0.id == "e2.0" }?.reaction, "😂")
    }

    func testAReactionTakenAwayIsGoneAfterARestart() async throws {
        server.on("GET /conversation", .status(200, page))
        server.on("DELETE /conversation/reactions/e1.0", .status(204))
        let first = phone()
        _ = try await first.conversation()
        await first.settled()
        XCTAssertEqual(phone().held()?.messages.first { $0.id == "e1.0" }?.reaction, "🙏", "kept as the backend gave it")

        try await first.react(to: "e1.0", with: nil)

        XCTAssertNil(try XCTUnwrap(phone().held()).messages.first { $0.id == "e1.0" }?.reaction)
    }

    func testAReactionTheBackendRefusedIsNotKept() async throws {
        server.on("GET /conversation", .status(200, page))
        server.on("PUT /conversation/reactions/e2.0", .status(404))
        let first = phone()
        _ = try await first.conversation()
        await first.settled()

        await XCTAssertThrowsErrorAsync(try await first.react(to: "e2.0", with: "👍")) { _ in }

        XCTAssertNil(try XCTUnwrap(phone().held()).messages.first { $0.id == "e2.0" }?.reaction)
    }

    func testACopyKeptBeforeReactionsStillOpens() throws {
        let before = #"{"id": "e1.0", "author": "marcel", "text": "Hi", "isArriving": false, "jobLines": []}"#

        let message = try JSONDecoder().decode(ChatMessage.self, from: Data(before.utf8))

        XCTAssertEqual(message.text, "Hi")
        XCTAssertNil(message.reaction)
    }
}

/// `XCTAssertThrowsError` for an `async` expression.
func XCTAssertThrowsErrorAsync<T>(_ expression: @autoclosure () async throws -> T, file: StaticString = #filePath,
                                  line: UInt = #line, _ handler: (Error) -> Void) async {
    do {
        _ = try await expression()
        XCTFail("no error was thrown", file: file, line: line)
    } catch {
        handler(error)
    }
}
