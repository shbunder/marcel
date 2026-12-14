import Foundation
import MarcelCore
import XCTest

@testable import MarcelChat

/// The conversation speaks of the member's assistant by the name they gave it (ADR-018): from pairing at once, from
/// every load of the conversation after that, and from what was kept after a restart. "Marcel" when nobody said.
@MainActor
final class AssistantNameTests: XCTestCase {
    private var transport: HandTransport!
    private var tokens: Tokens!
    private var backends: Backends!

    override func setUp() async throws {
        transport = HandTransport()
        tokens = Tokens()
        backends = Backends()
    }

    private func pairing(answering assistant: Assistant? = nil) -> Pairing {
        Pairing(service: Service(assistant: assistant), tokens: tokens, backends: backends)
    }

    /// The chat as the app makes it for a paired phone.
    private func chat(for pairing: Pairing) throws -> ChatModel {
        let backend = try XCTUnwrap(pairing.backend)
        return ChatModel(transport: transport, assistant: backend.assistant, remember: { pairing.remember($0) })
    }

    func testAfterPairingWithJunoThePlaceholderSaysMessageJuno() async throws {
        let pairing = pairing(answering: Assistant(name: "Juno", tone: "warm"))
        try await pairing.pair("https://marcel.example.org/pair#code")

        let model = try chat(for: pairing)

        XCTAssertEqual(model.assistantName, "Juno")
        XCTAssertEqual(model.placeholder, "Message Juno…")
        XCTAssertEqual(model.fieldLabel, "Message to Juno")
    }

    func testAfterPairingWithAnOlderBackendItIsMarcel() async throws {
        let pairing = pairing(answering: nil)
        try await pairing.pair("https://marcel.example.org/pair#code")

        let model = try chat(for: pairing)

        XCTAssertEqual(model.placeholder, "Message Marcel…")
    }

    func testALoadWithANewNameShowsItAndKeepsItForTheNextRestart() async throws {
        let pairing = pairing(answering: Assistant(name: "Juno", tone: "warm"))
        try await pairing.pair("https://marcel.example.org/pair#code")
        let model = try chat(for: pairing)
        transport.conversationIs([], assistant: Assistant(name: "Pip", tone: "playful"))

        await model.reload()

        XCTAssertEqual(model.placeholder, "Message Pip…")
        let restarted = try chat(for: self.pairing())
        XCTAssertEqual(restarted.placeholder, "Message Pip…", "the new name is there at once after a restart")
    }

    func testTheNameSurvivesARestart() async throws {
        try await pairing(answering: Assistant(name: "Juno", tone: "warm")).pair("https://marcel.example.org/pair#code")

        let restarted = try chat(for: pairing())

        XCTAssertEqual(restarted.placeholder, "Message Juno…")
    }

    func testALoadFromAnOlderBackendKeepsTheNameShown() async {
        let model = ChatModel(transport: transport, assistant: Assistant(name: "Juno"))
        transport.conversationIs([])

        await model.reload()

        XCTAssertEqual(model.assistantName, "Juno")
    }

    func testAnApprovalIsSpokenOfByTheAssistantsName() async {
        let model = ChatModel(transport: transport, assistant: Assistant(name: "Juno"))
        model.draft = "Mail the plumber"
        let turn = model.send()
        for _ in 0..<2000 where transport.sent.isEmpty { try? await Task.sleep(for: .milliseconds(1)) }
        transport.askApproval()
        await turn?.value

        XCTAssertEqual(model.messages.last?.text, "Juno wants to do something; approvals come later.")
    }

    func testAMessageJunoDidNotAnswerSaysSo() async {
        let model = ChatModel(transport: transport, assistant: Assistant(name: "Juno"))
        model.draft = "Hi"
        let turn = model.send()
        for _ in 0..<2000 where transport.sent.isEmpty { try? await Task.sleep(for: .milliseconds(1)) }
        transport.breakOff(TransportError.unreachable)
        await turn?.value

        XCTAssertEqual(model.unsent.first?.reason,
                       "Juno is out of reach. Check that this phone is online, then try again.")
    }
}

/// `POST /pair`, answering with an assistant or, like an older backend, without one.
private struct Service: PairingService {
    var assistant: Assistant?
    func answer(for link: PairingLink) async throws -> PairingAnswer {
        PairingAnswer(token: "app-token", assistant: assistant)
    }
}

private final class Tokens: TokenStore, @unchecked Sendable {
    private var kept: String?
    func token() throws -> String? { kept }
    func save(_ token: String) throws { kept = token }
    func delete() throws { kept = nil }
}

/// What pairing keeps, as the app's settings keep it across a restart: encoded and read back.
private final class Backends: PairedBackendStore, @unchecked Sendable {
    private var kept: Data?
    func load() -> PairedBackend? { kept.flatMap { try? JSONDecoder().decode(PairedBackend.self, from: $0) } }
    func save(_ backend: PairedBackend) throws { kept = try JSONEncoder().encode(backend) }
    func clear() { kept = nil }
}
