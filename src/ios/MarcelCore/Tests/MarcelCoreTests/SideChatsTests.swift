import Foundation
import XCTest

@testable import MarcelCore

/// The side chats of a member, as marcel-agent keeps them (ADR-017): the list, starting one, and a side chat's own
/// conversation and turns, which go to its own addresses and never to the main conversation's.
final class SideChatsTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private let address = URL(string: "https://marcel.example.org")!

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
    }

    private var clients: BackendSideChats {
        BackendSideChats(address: address, tokens: tokens, session: server.session)
    }

    // MARK: The list and starting one

    func testTheListIsReadWithTheTokenAndKeepsTheOrderItCameIn() async throws {
        server.on("GET /side-chats", .status(200, """
            {"side_chats":[{"id":"b","title":"Trip to Ghent","updated":"2026-12-21T10:00:00+00:00"},\
            {"id":"a","title":null,"updated":"2026-12-20T09:00:00.123456+00:00"}]}
            """))

        let chats = try await clients.list()

        XCTAssertEqual(chats.map(\.id), ["b", "a"])
        XCTAssertEqual(chats.map(\.title), ["Trip to Ghent", nil])
        // When each last changed, for the day on its line (MAR-346), with or without fractions of a second.
        XCTAssertEqual(chats[0].updated, Date(timeIntervalSince1970: 1_797_847_200))
        XCTAssertEqual(try XCTUnwrap(chats[1].updated).timeIntervalSince1970, 1_797_757_200.123, accuracy: 0.001)
        XCTAssertEqual(server.requests.first?.headers["Authorization"], "Bearer the-app-token")
    }

    func testStartingOneAsksForANewSideChatAndGivesItBack() async throws {
        server.on("POST /side-chats", .status(201, #"{"id":"new-1","title":null,"updated":"2026-12-21T10:00:00+00:00"}"#))

        let chat = try await clients.start()

        XCTAssertEqual(chat, SideChat(id: "new-1", title: nil, updated: Date(timeIntervalSince1970: 1_797_847_200)))
        XCTAssertEqual(server.requests.first?.method, "POST")
    }

    func testAListThatFailsSaysWhy() async {
        server.on("GET /side-chats", .status(401))
        do {
            _ = try await clients.list()
            XCTFail("a refused token must throw")
        } catch {
            XCTAssertEqual(error as? TransportError, .signedOut)
        }

        server.on("GET /side-chats", .offline)
        do {
            _ = try await clients.list()
            XCTFail("no network must throw")
        } catch {
            XCTAssertEqual(error as? TransportError, .unreachable)
        }
    }

    // MARK: Deleting one, and sending an answer to the conversation

    func testDeletingASideChatAsksForItAndAcceptsTheNoContentAnswer() async throws {
        server.on("DELETE /side-chats/side-1", .status(204))

        try await clients.delete("side-1")

        XCTAssertEqual(server.requests.first?.method, "DELETE")
        XCTAssertEqual(server.requests.first?.path, "/side-chats/side-1")
        XCTAssertEqual(server.requests.first?.headers["Authorization"], "Bearer the-app-token")
    }

    func testASideChatThatIsGoneSaysSoWhenDeleted() async {
        server.on("DELETE /side-chats/side-1", .status(404))
        do {
            try await clients.delete("side-1")
            XCTFail("a chat that is gone must throw")
        } catch {
            XCTAssertEqual(error as? TransportError, .refused(404))
        }
    }

    func testAnAnswerSentToTheConversationIsPostedWithItsText() async throws {
        server.on("POST /side-chats/side-1/to-conversation", .status(201, "{}"))

        try await clients.sendToConversation("Use the blue plan.", from: "side-1")

        XCTAssertEqual(server.requests.first?.method, "POST")
        XCTAssertEqual(server.requests.first?.path, "/side-chats/side-1/to-conversation")
        XCTAssertEqual(server.requests.first?.json?["text"] as? String, "Use the blue plan.")
    }

    func testAnAnswerThatCannotBeSentSaysWhy() async {
        server.on("POST /side-chats/side-1/to-conversation", .offline)
        do {
            try await clients.sendToConversation("x", from: "side-1")
            XCTFail("no network must throw")
        } catch {
            XCTAssertEqual(error as? TransportError, .unreachable)
        }
    }

    func testTheAnswersAlreadySentFromASideChatAreReadFromTheMainConversation() async throws {
        server.on("GET /conversation", .status(200, """
            {"messages": [
                {"id": "a", "role": "user", "content": "Plan my week"},
                {"id": "c", "role": "activity", "activityType": "side_chat_note",
                 "content": {"side_chat_id": "side-1", "title": "Plan", "text": "Use the blue plan."}},
                {"id": "d", "role": "activity", "activityType": "side_chat_note",
                 "content": {"side_chat_id": "side-2", "title": null, "text": "Another one."}}
            ], "running": false, "times": {}}
            """))

        let sent = try await clients.sentToConversation(from: "side-1")

        XCTAssertEqual(sent, ["Use the blue plan."])
        XCTAssertEqual(server.requests.first?.path, "/conversation")
    }

    // MARK: A side chat's own conversation and turns

    func testASideChatsConversationIsLoadedFromItsOwnAddress() async throws {
        // The same shape as the main conversation's answer (the fixture recorded from marcel-agent).
        let fixture = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appending(path: "Fixtures/conversation.json")
        server.on("GET /side-chats/side-1", .status(200, try String(contentsOf: fixture, encoding: .utf8)))
        let transport = BackendTransport(address: address, tokens: tokens, session: server.session)

        let conversation = try await transport.sideChat("side-1").conversation()

        XCTAssertEqual(conversation.messages.first?.text, "Hello Marcel")
        XCTAssertEqual(server.requests.map(\.path), ["/side-chats/side-1"])
    }

    func testASideChatsTurnIsPostedToItsOwnAgentAddress() async throws {
        server.on("POST /side-chats/side-1/agent", .stream(
            "data: {\"type\":\"RUN_STARTED\",\"threadId\":\"from-the-app\",\"runId\":\"turn-1\"}\n\n"
                + "data: {\"type\":\"RUN_FINISHED\",\"threadId\":\"from-the-app\",\"runId\":\"turn-1\"}\n\n"))
        let transport = BackendTransport(address: address, tokens: tokens, session: server.session)

        for try await _ in transport.sideChat("side-1").send("Hello", id: "turn-1", earlier: []) {}

        XCTAssertEqual(server.requests.map(\.path), ["/side-chats/side-1/agent"])
        XCTAssertEqual(server.requests.first?.json?["runId"] as? String, "turn-1")
    }

    func testTheMainConversationNeverGoesToASideChatsAddress() async throws {
        server.on("GET /side-chats/side-1", .status(200, #"{"messages":[],"running":false,"times":{}}"#))
        server.on("GET /conversation", .status(200, #"{"messages":[],"running":false,"times":{}}"#))
        let transport = BackendTransport(address: address, tokens: tokens, session: server.session)

        _ = try await transport.sideChat("side-1").conversation()
        _ = try await transport.conversation()

        XCTAssertEqual(server.requests.map(\.path), ["/side-chats/side-1", "/conversation"])
    }

    func testASideChatHasNoEarlierMessagesToAskFor() async throws {
        let transport = BackendTransport(address: address, tokens: tokens, session: server.session)

        let page = try await transport.sideChat("side-1").earlier(before: "m1")

        XCTAssertEqual(page.messages, [])
        XCTAssertTrue(server.requests.isEmpty, "a side chat's older messages are not asked of the backend")
    }

    func testASideChatDoesNotListenToTheMainConversationsChanges() async throws {
        let transport = BackendTransport(address: address, tokens: tokens, session: server.session)

        XCTAssertNil(transport.sideChat("side-1").liveChanges(), "the live stream is the main conversation's")
        XCTAssertTrue(server.requests.isEmpty)
    }
}
