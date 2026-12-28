import Foundation
import XCTest

@testable import MarcelCore

/// How the app asks marcel-agent what changed in the conversation, and reads the answer (MAR-161, MAR-141).
final class ConversationChangesTests: XCTestCase {
    private let server = StubServer()

    private func transport() -> BackendTransport {
        BackendTransport(address: URL(string: "https://marcel.example.org")!, tokens: OneToken(), session: server.session)
    }

    func testTheNewestPageSaysTheNumberOfTheLatestChange() async throws {
        server.on("GET /conversation",
            .status(200, #"{"messages": [], "times": {}, "older": null, "latest": {"number": 7, "entry": "e7"}}"#))
        let now = try await transport().conversation()
        XCTAssertEqual(now.latest, ConversationMark(number: 7, entry: "e7"))
    }

    func testWhatCameAfterANumberIsAskedWithTheEntryOfThatNumber() async throws {
        server.on("GET /conversation",
            .status(200, #"""
                {"fits": true, "latest": {"number": 9, "entry": "e9"}, "changes": [
                  {"number": 8, "op": "remove", "entry": "e6", "messages": ["m6", "m7"]},
                  {"number": 9, "op": "add", "entry": "e9", "times": {},
                   "messages": [{"id": "m9", "role": "user", "content": "Hi"}]}]}
                """#))

        let changes = try await transport().changes(after: ConversationMark(number: 7, entry: "e 7"))

        XCTAssertEqual(server.requests.first?.query, "after=7&after_entry=e%207")
        XCTAssertEqual(changes, ConversationChanges(fits: true, changes: [
            .init(isAdded: false, entry: "e6", messages: ["m6", "m7"]),
            .init(isAdded: true, entry: "e9", messages: ["m9"]),
        ]))
    }

    func testBeforeAnyChangeThereIsNoEntryToName() async throws {
        server.on("GET /conversation",
            .status(200, #"{"fits": true, "latest": {"number": 0, "entry": null}, "changes": []}"#))
        _ = try await transport().changes(after: ConversationMark(number: 0, entry: nil))
        XCTAssertEqual(server.requests.first?.query, "after=0")
    }

    func testACopyThatIsNotTheServersIsSaidNotToFit() async throws {
        server.on("GET /conversation",
            .status(200, #"{"fits": false, "latest": {"number": 2, "entry": "e2"}, "changes": []}"#))
        let changes = try await transport().changes(after: ConversationMark(number: 7, entry: "e7"))
        XCTAssertEqual(changes, ConversationChanges(fits: false))
    }

    func testAskingWhatChangedFailsLikeALoad() async {
        for (answer, expected) in [(StubServer.Answer.offline, TransportError.unreachable), (.status(401), .signedOut),
                                   (.status(500), .refused(500))] {
            server.on("GET /conversation", answer)
            do {
                _ = try await transport().changes(after: ConversationMark(number: 1, entry: "e1"))
                XCTFail("expected \(expected)")
            } catch { XCTAssertEqual(error as? TransportError, expected) }
        }
    }
}

private struct OneToken: TokenSource {
    func token() throws -> String? { "token" }
}
