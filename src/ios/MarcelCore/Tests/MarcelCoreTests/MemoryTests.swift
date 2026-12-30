import Foundation
import XCTest

@testable import MarcelCore

/// What the member's Marcel remembers (MAR-240): the "remembered" mark of a note Marcel wrote, as it arrives and as the
/// conversation gives it again after a reload, and the client of `/memory`.
final class MemoryMarkTests: XCTestCase {
    /// `remembered.json`: `GET /conversation` of a real marcel-agent after Marcel wrote a note, with the scripted model.
    private func recorded() throws -> [ChatMessage] {
        try ConversationHistory.messages(from: Data(contentsOf: ReplyTests.fixtures.appending(path: "remembered.json")))
    }

    func testTheMarkArrivesWithTheReply() {
        let line = #"data: {"type":"ACTIVITY_SNAPSHOT","timestamp":1798592974412,"messageId":"pyd_ai_4d-remembered","activityType":"memory_saved","content":{"note":"drinks.md","text":"Ann likes tea (2026-12-30)."}}"#
        let event = AGUIEvent(line: line)
        let mark = Remembered(id: "pyd_ai_4d-remembered", note: "drinks.md", text: "Ann likes tea (2026-12-30).")
        XCTAssertEqual(event, .remembered(mark))

        var reply = Reply()
        reply.apply(.runStarted(runId: "r"))
        reply.apply(event!)
        XCTAssertEqual(reply.remembered, [mark])
    }

    func testAMarkWithoutANoteIsNoMark() {
        let line = #"data: {"type":"ACTIVITY_SNAPSHOT","messageId":"x","activityType":"memory_saved","content":{"text":"t"}}"#
        XCTAssertEqual(AGUIEvent(line: line), .other(type: "ACTIVITY_SNAPSHOT"))
        let empty = #"data: {"type":"ACTIVITY_SNAPSHOT","messageId":"x","activityType":"memory_saved","content":{"note":""}}"#
        XCTAssertEqual(AGUIEvent(line: empty), .other(type: "ACTIVITY_SNAPSHOT"))
        let words = #"data: {"type":"ACTIVITY_SNAPSHOT","messageId":"x","activityType":"memory_saved","content":"drinks.md"}"#
        XCTAssertEqual(AGUIEvent(line: words), .other(type: "ACTIVITY_SNAPSHOT"))
    }

    /// After a reload the mark is still under the reply that wrote the note, with the id the backend's note page names.
    func testTheMarkIsStillUnderTheReplyAfterAReload() throws {
        let rows = try recorded()

        XCTAssertEqual(rows.map(\.author), [.member, .marcel])
        XCTAssertEqual(rows[1].text, "Noted.")
        XCTAssertEqual(rows[1].work?.steps, ["write_memory"])
        XCTAssertEqual(rows[1].remembered.map(\.note), ["drinks.md"])
        XCTAssertEqual(rows[1].remembered.map(\.text), ["Ann likes tea (2026-12-30)."])
        XCTAssertTrue(rows[1].remembered[0].id.hasSuffix(".1"), rows[1].remembered[0].id)
    }

    /// A copy kept on the phone by a version before the marks has none; one kept after keeps them.
    func testThePhonesCopyKeepsTheMarks() throws {
        let mark = Remembered(id: "7.1", note: "drinks.md", text: "Ann likes tea")
        let row = ChatMessage(id: "r", author: .marcel, text: "Noted.", remembered: [mark])
        let kept = try JSONDecoder().decode(ChatMessage.self, from: JSONEncoder().encode(row))
        XCTAssertEqual(kept.remembered, [mark])

        let before = #"{"id":"r","author":"marcel","text":"Noted.","isArriving":false,"jobLines":[]}"#
        XCTAssertEqual(try JSONDecoder().decode(ChatMessage.self, from: Data(before.utf8)).remembered, [])
    }
}

/// `/memory` on the home server, with the phone's token.
final class BackendMemoryTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var client: BackendMemory!

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        client = BackendMemory(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                               session: server.session)
    }

    private func failure(_ work: () async throws -> Any) async -> MemoryError? {
        do {
            _ = try await work()
            return nil
        } catch {
            return error as? MemoryError
        }
    }

    func testTheGroupsAreAskedForWithThePhonesToken() async throws {
        server.on("GET /memory", .json(200, """
            {"groups": [{"title": null, "notes": [{"name": "MEMORY.md", "line": "Index"}]},
                        {"title": "People", "notes": [{"name": "ben.md", "line": "Ben is her brother"}]}]}
            """))

        let groups = try await client.groups()

        XCTAssertEqual(groups, [MemoryGroup(title: nil, notes: [MemoryLine(name: "MEMORY.md", line: "Index")]),
                                MemoryGroup(title: "People", notes: [MemoryLine(name: "ben.md", line: "Ben is her brother")])])
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.method, "GET")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Accept-Language"], "en")
    }

    func testOneNoteComesWithWhereItWasLearned() async throws {
        server.on("GET /memory/drinks.md", .json(200, """
            {"name": "drinks.md", "line": "Ann likes tea", "text": "- Ann likes tea\\n",
             "learned": {"message_id": "01a2.1", "at": "2026-12-30T01:09:34.413701+00:00"}, "side_chat_id": null}
            """))

        let note = try await client.note("drinks.md")

        XCTAssertEqual(note.name, "drinks.md")
        XCTAssertEqual(note.text, "- Ann likes tea\n")
        XCTAssertEqual(note.learned?.messageId, "01a2.1")
        XCTAssertEqual(note.learned?.at, ConversationHistory.date("2026-12-30T01:09:34.413701+00:00"))
        XCTAssertNil(note.sideChatId)
    }

    func testANoteFromBeforeTheMarksOrFromASideChat() async throws {
        server.on("GET /memory/old.md", .json(200, """
            {"name": "old.md", "line": "Old", "text": "Old", "learned": null, "side_chat_id": null}
            """))
        server.on("GET /memory/trip.md", .json(200, """
            {"name": "trip.md", "line": "Trip", "text": "Trip", "learned": {"message_id": "s.1", "at": null},
             "side_chat_id": "side-1"}
            """))

        let old = try await client.note("old.md")
        let trip = try await client.note("trip.md")

        XCTAssertNil(old.learned)
        XCTAssertEqual(trip.learned, MemoryNote.Learned(messageId: "s.1", at: nil))
        XCTAssertEqual(trip.sideChatId, "side-1")
    }

    func testForgetThisDeletesTheNote() async throws {
        server.on("DELETE /memory/drinks.md", .status(204))

        try await client.forget("drinks.md")

        XCTAssertEqual(server.requests.map(\.method), ["DELETE"])
        XCTAssertEqual(server.requests.map(\.path), ["/memory/drinks.md"])
        XCTAssertEqual(server.requests.first?.headers["Authorization"], "Bearer the-app-token")
    }

    func testWhatGoesWrongIsSaid() async {
        server.on("DELETE /memory/gone.md", .json(404, #"{"detail": "There is no note of that name in your memory."}"#))
        server.on("GET /memory", .status(401))
        server.on("GET /memory/x.md", .status(500))
        server.on("GET /memory/odd.md", .json(200, #"{"name": 1}"#))
        server.on("GET /memory/far.md", .offline)
        server.on("GET /memory/tunnel.md", .tunnel(502))

        let gone = await failure { try await self.client.forget("gone.md") }
        let signedOut = await failure { try await self.client.groups() }
        let broke = await failure { try await self.client.note("x.md") }
        let odd = await failure { try await self.client.note("odd.md") }
        let far = await failure { try await self.client.note("far.md") }
        let tunnel = await failure { try await self.client.note("tunnel.md") }

        XCTAssertEqual(gone, .gone)
        XCTAssertEqual(signedOut, .signedOut)
        XCTAssertEqual(broke, .unexpected(500))
        XCTAssertEqual(odd, .unexpected(200))
        XCTAssertEqual(far, .outOfReach)
        XCTAssertEqual(tunnel, .outOfReach)
        XCTAssertEqual(MemoryError.gone.sentence, "This note is no longer in your memory.")
    }

    func testWithoutATokenNothingIsAsked() async {
        try? tokens.delete()

        let error = await failure { try await self.client.groups() }

        XCTAssertEqual(error, .signedOut)
        XCTAssertEqual(server.requests.count, 0)
    }
}

/// The memory kept in the app, for previews and tests, forgets as the home server does.
final class MemoryInTheAppTests: XCTestCase {
    func testForgettingTakesTheNoteAndAnEmptyGroupAway() async throws {
        let memory = MemoryInTheApp(groups: [MemoryGroup(title: "People", notes: [MemoryLine(name: "b.md", line: "B")])],
                                    notes: [MemoryNote(name: "b.md", line: "B", text: "B")])

        try await memory.forget("b.md")

        let groups = try await memory.groups()
        XCTAssertEqual(groups, [])
        let forgotten = await memory.forgotten
        XCTAssertEqual(forgotten, ["b.md"])
        do {
            try await memory.forget("b.md")
            XCTFail("forgotten twice")
        } catch {
            XCTAssertEqual(error as? MemoryError, .gone)
        }
    }
}
