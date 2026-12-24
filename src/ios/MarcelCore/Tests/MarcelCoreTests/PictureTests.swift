import Foundation
import XCTest

@testable import MarcelCore

/// MAR-229: a picture Marcel showed arrives as an AG-UI activity, stays in the conversation, and is fetched from the
/// member's own `outputs/` with the phone's app token.
final class PictureTests: XCTestCase {
    private static let shown =
        #"data: {"type":"ACTIVITY_SNAPSHOT","messageId":"picture-1","activityType":"picture","#
        + #""content":{"name":"chart.svg","kind":"svg","address":"/files/outputs/chart.svg?as=png"}}"#

    // MARK: While the reply arrives

    func testAPictureMarcelShowsIsPartOfItsReply() throws {
        let reply = Reply.reading([
            #"data: {"type":"TOOL_CALL_START","toolCallId":"t1","toolCallName":"show_picture"}"#,
            #"data: {"type":"TOOL_CALL_RESULT","toolCallId":"t1","messageId":"r1","content":"Shown."}"#,
            Self.shown,
            #"data: {"type":"TEXT_MESSAGE_CONTENT","messageId":"m1","delta":"Here it is."}"#,
        ])

        XCTAssertEqual(reply.pictures, [try XCTUnwrap(Picture(name: "chart.svg", address: "/files/outputs/chart.svg?as=png"))])
        XCTAssertEqual(reply.text, "Here it is.")
    }

    func testAPictureLineWithoutAnOwnPictureAddressIsNotShown() {
        let reply = Reply.reading([
            #"data: {"type":"ACTIVITY_SNAPSHOT","activityType":"picture","content":{"name":"x","address":"/conversation"}}"#,
            #"data: {"type":"ACTIVITY_SNAPSHOT","activityType":"picture","content":{"name":"x","address":"https://evil.example/x.png"}}"#,
            #"data: {"type":"ACTIVITY_SNAPSHOT","activityType":"picture","content":{"name":"x","address":"/files/outputs/../../agent"}}"#,
            #"data: {"type":"ACTIVITY_SNAPSHOT","activityType":"picture","content":{"name":"x"}}"#,
            #"data: {"type":"ACTIVITY_SNAPSHOT","activityType":"picture"}"#,
        ])

        XCTAssertEqual(reply.pictures, [])
    }

    func testTwoPicturesOfOneTurnAreBothShownInOrder() {
        let second = Self.shown.replacingOccurrences(of: "chart.svg", with: "map.png")
            .replacingOccurrences(of: "?as=png", with: "")

        let reply = Reply.reading([Self.shown, second])

        XCTAssertEqual(reply.pictures.map(\.name), ["chart.svg", "map.png"])
        XCTAssertEqual(reply.pictures.map(\.address), ["/files/outputs/chart.svg?as=png", "/files/outputs/map.png"])
    }

    // MARK: After a reload

    private static let conversation = """
    {"messages": [
        {"id": "a", "role": "user", "content": "Draw the week"},
        {"id": "b", "role": "assistant", "content": "",
         "toolCalls": [{"id": "t1", "type": "function", "function": {"name": "show_picture", "arguments": "{}"}}]},
        {"id": "c", "role": "tool", "toolCallId": "t1", "content": "Shown."},
        {"id": "d", "role": "activity", "activityType": "picture",
         "content": {"name": "week.svg", "kind": "svg", "address": "/files/outputs/week.svg?as=png"}},
        {"id": "d2", "role": "activity", "activityType": "picture", "content": {"name": "x", "address": "/agent"}},
        {"id": "e", "role": "assistant", "content": "Here is your week."},
        {"id": "f", "role": "user", "content": "Thanks"}
    ], "times": {}}
    """

    func testAPictureStaysUnderTheReplyItBelongsToAfterAReload() throws {
        let rows = try ConversationHistory.messages(from: Data(Self.conversation.utf8))

        XCTAssertEqual(rows.map(\.text), ["Draw the week", "Here is your week.", "Thanks"])
        XCTAssertEqual(rows.map { $0.pictures.map(\.address) }, [[], ["/files/outputs/week.svg?as=png"], []])
    }

    func testAPictureInTheCopyOnThePhoneIsKept() throws {
        let row = ChatMessage(id: "b", author: .marcel, text: "Here.",
                              pictures: [try XCTUnwrap(Picture(name: "a.png", address: "/files/outputs/a.png"))])

        let again = try JSONDecoder().decode(ChatMessage.self, from: JSONEncoder().encode(row))

        XCTAssertEqual(again, row)
    }

    func testARowKeptBeforePicturesCameIsReadWithoutPictures() throws {
        let kept = #"{"id": "b", "author": "marcel", "text": "Hi", "isArriving": false, "jobLines": []}"#

        let row = try JSONDecoder().decode(ChatMessage.self, from: Data(kept.utf8))

        XCTAssertEqual(row, ChatMessage(id: "b", author: .marcel, text: "Hi"))
    }

    // MARK: Fetching it

    private var server: StubServer!
    private var transport: BackendTransport!

    private func backend(at address: String = "https://marcel.example.org") throws -> BackendTransport {
        server = StubServer()
        let tokens = MemoryTokens()
        try tokens.save("the-app-token")
        return BackendTransport(address: URL(string: address)!, tokens: tokens, session: server.session)
    }

    func testThePictureIsFetchedFromItsAddressWithTheAppToken() async throws {
        let transport = try backend()
        server.on("GET /files/outputs/my chart.svg", .status(200, "PNG"))

        let data = try await transport.picture(at: "/files/outputs/my%20chart.svg?as=png")

        XCTAssertEqual(data, Data("PNG".utf8))
        let request = try XCTUnwrap(server.requests.last)
        XCTAssertEqual(request.rawPath, "/files/outputs/my%20chart.svg")
        XCTAssertEqual(request.query, "as=png")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
    }

    func testABackendAddressEndingInASlashStillGivesTheRightAddress() async throws {
        let transport = try backend(at: "https://marcel.example.org/")
        server.on("GET /files/outputs/a.png", .status(200, "PNG"))

        _ = try await transport.picture(at: "/files/outputs/a.png")

        XCTAssertEqual(server.requests.last?.rawPath, "/files/outputs/a.png")
    }

    func testAPictureTheBackendDoesNotHaveIsRefused() async throws {
        let transport = try backend()
        server.on("GET /files/outputs/gone.png", .status(404))

        await assertFails(with: .refused(404)) { try await transport.picture(at: "/files/outputs/gone.png") }
    }

    func testASignedOutPhoneGetsNoPicture() async throws {
        let transport = try backend()
        server.on("GET /files/outputs/a.png", .status(401))

        await assertFails(with: .signedOut) { try await transport.picture(at: "/files/outputs/a.png") }
    }

    func testAnOfflinePhoneIsToldTheBackendIsOutOfReach() async throws {
        let transport = try backend()
        server.on("GET /files/outputs/a.png", .offline)

        await assertFails(with: .unreachable) { try await transport.picture(at: "/files/outputs/a.png") }
    }

    func testNothingButTheMembersOwnPicturesIsAskedFor() async throws {
        let transport = try backend()

        for address in ["/conversation", "/files/outputs/../../agent", "https://evil.example/x.png"] {
            await assertFails(with: .refused(404)) { try await transport.picture(at: address) }
        }
        XCTAssertEqual(server.requests.count, 0)
    }

    func testAStandInTransportHasNoPictures() async {
        let canned = CannedTransport(reply: { _ in "" })

        await assertFails(with: .refused(404)) { try await canned.picture(at: "/files/outputs/a.png") }
    }

    private func assertFails(with expected: TransportError, _ fetch: () async throws -> Data,
                             file: StaticString = #filePath, line: UInt = #line) async {
        do {
            _ = try await fetch()
            XCTFail("the picture was fetched", file: file, line: line)
        } catch {
            XCTAssertEqual(error as? TransportError, expected, file: file, line: line)
        }
    }
}
