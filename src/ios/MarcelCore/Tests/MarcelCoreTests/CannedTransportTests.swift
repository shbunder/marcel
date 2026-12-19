import XCTest

@testable import MarcelCore

/// The stand-in for the backend: a fixed reply that arrives piece by piece, like a real one will.
final class CannedTransportTests: XCTestCase {
    /// The pieces as they arrived: what each update added to the reply.
    private func pieces(_ transport: CannedTransport, saying text: String) async throws -> [String] {
        try await Self.pieces(of: transport.send(text))
    }

    static func pieces(of updates: AsyncThrowingStream<TurnUpdate, Error>) async throws -> [String] {
        var pieces: [String] = []
        var shown = ""
        for try await update in updates {
            guard case .reply(let reply) = update, reply.text != shown else { continue }
            pieces.append(String(reply.text.dropFirst(shown.count)))
            shown = reply.text
        }
        return pieces
    }

    func testTheTurnEndsFinished() async throws {
        let transport = CannedTransport(thinking: .zero, between: .zero) { _ in "Done." }
        var last: Reply?
        for try await case .reply(let reply) in transport.send("Hi") { last = reply }
        XCTAssertEqual(last?.outcome, .finished)
        XCTAssertEqual(last?.text, "Done.")
    }

    func testTheStandInHasTheConversationItWasGivenAndNoTurnToFollow() async throws {
        let said = ChatMessage(id: "a", author: .member, text: "Hi")
        let transport = CannedTransport(history: [said])
        let history = try await transport.conversation()
        XCTAssertEqual(history, Conversation(messages: [said], running: false))
        var followed = 0
        for try await _ in transport.follow() { followed += 1 }
        XCTAssertEqual(followed, 0)
    }

    func testTheReplyArrivesInSeveralPiecesThatAddUpToTheWholeReply() async throws {
        let transport = CannedTransport(thinking: .zero, between: .zero) { _ in "One two three, four." }
        let pieces = try await pieces(transport, saying: "Hi")
        XCTAssertEqual(pieces, ["One ", "two ", "three, ", "four."])
        XCTAssertEqual(pieces.joined(), "One two three, four.")
    }

    func testLineBreaksInTheReplyAreKept() async throws {
        let transport = CannedTransport(thinking: .zero, between: .zero) { _ in "A list:\n\n- one\n- two" }
        let pieces = try await pieces(transport, saying: "Hi")
        XCTAssertEqual(pieces.joined(), "A list:\n\n- one\n- two")
        XCTAssertGreaterThan(pieces.count, 3)
    }

    func testTheStandInReplySaysItIsCannedAndRepeatsWhatWasSaid() async throws {
        let transport = CannedTransport(thinking: .zero, between: .zero)
        let reply = try await pieces(transport, saying: "What is for dinner?").joined()
        XCTAssertTrue(reply.contains("What is for dinner?"), reply)
        XCTAssertTrue(reply.localizedCaseInsensitiveContains("not connected"), reply)
    }

    func testThePiecesComeOneAfterTheOtherNotAllAtOnce() async throws {
        let transport = CannedTransport(thinking: .zero, between: .milliseconds(20)) { _ in "One two three" }
        let clock = ContinuousClock()
        var arrivals: [ContinuousClock.Instant] = []
        for try await case .reply(let reply) in transport.send("Hi") where reply.outcome == nil {
            arrivals.append(clock.now)
        }
        XCTAssertEqual(arrivals.count, 3)
        XCTAssertGreaterThanOrEqual(arrivals[2] - arrivals[0], .milliseconds(30), "two pauses between three pieces")
    }

    func testStoppingListeningStopsTheReply() async throws {
        let transport = CannedTransport(thinking: .zero, between: .seconds(30)) { _ in "One two three" }
        let listening = Task { try await Self.pieces(of: transport.send("Hi")) }
        try await Task.sleep(for: .milliseconds(50))
        listening.cancel()
        // Without cancellation this would wait a minute for the other two pieces.
        let pieces = try await listening.value
        XCTAssertEqual(pieces, ["One "])
    }
}

extension ChatTransport {
    /// Sends a new message under an id nobody looks at.
    func send(_ text: String) -> AsyncThrowingStream<TurnUpdate, Error> {
        send(text, id: UUID().uuidString, earlier: [])
    }
}
