import Foundation
import XCTest

@testable import MarcelCore

/// The name the member gave their assistant (ADR-018): it comes with pairing and with every load of the conversation,
/// it is kept with the pairing so it is there after a restart, and an older backend that does not say means Marcel.
final class AssistantNameTests: XCTestCase {
    private var server: StubServer!
    private var defaults: UserDefaults!
    private var suite: String!

    override func setUp() {
        server = StubServer()
        suite = "marcel.tests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
    }

    private func pairing(_ tokens: MemoryTokens = MemoryTokens()) -> Pairing {
        Pairing(service: BackendPairingService(session: server.session), tokens: tokens,
                backends: UserDefaultsPairedBackendStore(defaults: defaults))
    }

    private static let pairedAsJuno = #"""
        {"token": "t", "member": {"id": "ben", "name": "Ben", "role": "child"},
         "assistant": {"name": "Juno", "tone": "warm"}}
        """#

    // MARK: Pairing

    func testThePairingAnswerBringsTheAssistantsNameAndTone() async throws {
        server.on("POST /pair", .status(200, Self.pairedAsJuno))

        let answer = try await BackendPairingService(session: server.session)
            .answer(for: try PairingLink("https://marcel.example.org/pair#code"))

        XCTAssertEqual(answer.token, "t")
        XCTAssertEqual(answer.assistant, Assistant(name: "Juno", tone: "warm"))
    }

    func testAnOlderPairingAnswerWithoutAnAssistantMeansMarcel() async throws {
        server.on("POST /pair", .status(200, #"{"token": "t", "member": {"id": "ben", "name": "Ben"}}"#))

        let backend = try await pairing().pair("https://marcel.example.org/pair#code")

        XCTAssertNil(backend.assistant)
        XCTAssertEqual(backend.assistantName, "Marcel")
    }

    func testAnAssistantThatCannotBeReadDoesNotStopPairing() async throws {
        server.on("POST /pair", .status(200, #"{"token": "t", "assistant": {"tone": 3}}"#))

        let backend = try await pairing().pair("https://marcel.example.org/pair#code")

        XCTAssertEqual(backend.assistantName, "Marcel")
    }

    func testTheNameIsKeptWithThePairingAndIsThereAfterARestart() async throws {
        server.on("POST /pair", .status(200, Self.pairedAsJuno))
        let tokens = MemoryTokens()
        _ = try await pairing(tokens).pair("https://marcel.example.org/pair#code")

        let restarted = pairing(tokens)

        XCTAssertEqual(restarted.backend?.assistantName, "Juno")
        XCTAssertEqual(restarted.backend?.assistant?.tone, "warm")
    }

    func testANewNameIsRememberedForTheNextRestart() async throws {
        server.on("POST /pair", .status(200, Self.pairedAsJuno))
        let tokens = MemoryTokens()
        let first = pairing(tokens)
        let paired = try await first.pair("https://marcel.example.org/pair#code")

        first.remember(Assistant(name: "Pip", tone: "playful"))

        let restarted = pairing(tokens)
        XCTAssertEqual(restarted.backend?.assistant, Assistant(name: "Pip", tone: "playful"))
        XCTAssertEqual(restarted.backend?.address, paired.address, "the rest of the pairing is unchanged")
        XCTAssertEqual(restarted.backend?.pairedAt, paired.pairedAt)
    }

    func testRememberingANameWhenNotPairedKeepsNothing() {
        let pairing = pairing()

        pairing.remember(Assistant(name: "Pip"))

        XCTAssertNil(defaults.data(forKey: UserDefaultsPairedBackendStore.key))
    }

    func testAPairingKeptBeforeTheNameWasRecordedMeansMarcel() throws {
        let old = Data(#"{"address": "https://marcel.example.org"}"#.utf8)
        let backend = try JSONDecoder().decode(PairedBackend.self, from: old)
        XCTAssertNil(backend.assistant)
        XCTAssertEqual(backend.assistantName, "Marcel")
    }

    // MARK: The conversation

    func testTheConversationBringsTheCurrentName() throws {
        let json = #"{"messages": [], "times": {}, "running": false, "assistant": {"name": "Juno", "tone": "plain"}}"#

        let conversation = try ConversationHistory.conversation(from: Data(json.utf8))

        XCTAssertEqual(conversation.assistant, Assistant(name: "Juno", tone: "plain"))
    }

    func testAnOlderConversationWithoutAnAssistantSaysNothingAboutIt() throws {
        let conversation = try ConversationHistory.conversation(from: Data(#"{"messages": [], "times": {}}"#.utf8))
        XCTAssertNil(conversation.assistant)
    }

    func testTheTransportPassesTheNameOn() async throws {
        let tokens = MemoryTokens()
        try tokens.save("t")
        let transport = BackendTransport(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                                         session: server.session, retryDelays: [])
        server.on("GET /conversation", .status(200, #"{"messages": [], "times": {}, "assistant": {"name": "Juno"}}"#))

        let loaded = try await transport.conversation()

        XCTAssertEqual(loaded.assistant, Assistant(name: "Juno", tone: "plain"), "a missing tone is plain")
    }

    func testAnApprovalInTheConversationIsSpokenOfByTheAssistantsName() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Mail the plumber"},
            {"id": "b", "role": "assistant", "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "send_mail", "arguments": "{}"}}]}
        ], "times": {}, "assistant": {"name": "Juno", "tone": "warm"}}
        """

        let rows = try ConversationHistory.conversation(from: Data(json.utf8)).messages

        XCTAssertEqual(rows.last?.text, "Juno wants to do something; approvals come later.")
    }

    // MARK: Sentences that name the assistant

    func testALiveApprovalIsSpokenOfByTheAssistantsName() {
        var reply = Reply()
        reply.apply(.text(messageId: "m", delta: "Shall I?"))
        reply.apply(.runFinished(interrupts: ["Approve send_mail?"]))

        XCTAssertEqual(reply.shownText(assistant: "Juno"), "Shall I?\n\nJuno wants to do something; approvals come later.")
    }

    func testWhatWentWrongNamesTheAssistantButTheServerStaysMarcel() {
        XCTAssertEqual(TransportError.busy.sentence(assistant: "Juno"),
                       "Juno was still answering an earlier message, so this one was not sent.")
        XCTAssertEqual(TransportError.unreachable.sentence(assistant: "Juno"),
                       "Juno is out of reach. Check that this phone is online, then try again.")
        XCTAssertEqual(TransportError.lost.sentence(assistant: "Juno"), "The connection broke and Juno's answer was lost.")
        XCTAssertEqual(TransportError.notDelivered.sentence(assistant: "Juno"), "This message did not reach Juno.")
        XCTAssertEqual(TransportError.refused(500).sentence(assistant: "Juno"),
                       "Marcel's server could not take this (error 500).")
        XCTAssertEqual(TransportError.signedOut.sentence(assistant: "Juno"),
                       "This phone is no longer connected to Marcel. Ask for a new link to connect it again.")
        XCTAssertEqual(TransportError.busy.localizedDescription, TransportError.busy.sentence(assistant: "Marcel"))
    }
}
