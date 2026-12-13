import XCTest

@testable import MarcelCore

/// The stand-in for the backend: a fixed reply that arrives piece by piece, like a real one will.
final class CannedTransportTests: XCTestCase {
    private func pieces(_ transport: CannedTransport, saying text: String) async throws -> [String] {
        var pieces: [String] = []
        for try await piece in transport.send(text) { pieces.append(piece) }
        return pieces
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
        for try await _ in transport.send("Hi") { arrivals.append(clock.now) }
        XCTAssertEqual(arrivals.count, 3)
        XCTAssertGreaterThanOrEqual(arrivals[2] - arrivals[0], .milliseconds(30), "two pauses between three pieces")
    }

    func testStoppingListeningStopsTheReply() async throws {
        let transport = CannedTransport(thinking: .zero, between: .seconds(30)) { _ in "One two three" }
        let listening = Task {
            var pieces: [String] = []
            for try await piece in transport.send("Hi") { pieces.append(piece) }
            return pieces
        }
        try await Task.sleep(for: .milliseconds(50))
        listening.cancel()
        // Without cancellation this would wait a minute for the other two pieces.
        let pieces = try await listening.value
        XCTAssertEqual(pieces, ["One "])
    }
}
