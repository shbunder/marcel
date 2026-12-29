import Foundation
import XCTest

@testable import MarcelCore

/// The member's assistant, changed from the app (AVATAR-3): its name, tone or avatar, with `PATCH /assistant`.
final class AssistantChangeTests: XCTestCase {
    private var server: StubServer!
    private let tokens = MemoryTokens()

    override func setUp() async throws {
        server = StubServer()
        try tokens.save("app-token")
    }

    private var client: BackendAssistant {
        BackendAssistant(address: URL(string: "https://marcel.example.org/home")!, tokens: tokens, session: server.session)
    }

    private func error(_ change: AssistantChange = AssistantChange(name: "Juno")) async -> AssistantError? {
        do { _ = try await client.change(change) } catch { return error as? AssistantError }
        return nil
    }

    // MARK: Reading it

    func testPairingAndTheConversationBringTheAvatar() throws {
        let json = #"{"assistant": {"name": "Juno", "tone": "warm", "avatar": "frog-00k8-0jeq"}}"#
        XCTAssertEqual(Assistant.read(from: Data(json.utf8)),
                       Assistant(name: "Juno", tone: "warm", avatar: "frog-00k8-0jeq"))
    }

    func testNoAvatarYetIsNone() {
        for json in [#"{"assistant": {"name": "Juno", "tone": "warm", "avatar": null}}"#,
                     #"{"assistant": {"name": "Juno", "tone": "warm"}}"#] {
            XCTAssertEqual(Assistant.read(from: Data(json.utf8)), Assistant(name: "Juno", tone: "warm", avatar: nil))
        }
    }

    func testAnAssistantKeptBeforeAvatarsIsStillRead() throws {
        let kept = Data(#"{"name": "Juno", "tone": "warm"}"#.utf8)
        XCTAssertEqual(try JSONDecoder().decode(Assistant.self, from: kept), Assistant(name: "Juno", tone: "warm"))
    }

    // MARK: Changing it

    func testOnlyWhatChangesIsSentAndTheAnswerIsTheAssistantAsItIsNow() async throws {
        server.on("PATCH /home/assistant",
                  .status(200, #"{"name": "Juno", "tone": "warm", "avatar": "frog-00k8-0jeq"}"#))

        let now = try await client.change(AssistantChange(avatar: "frog-00k8-0jeq"))

        XCTAssertEqual(now, Assistant(name: "Juno", tone: "warm", avatar: "frog-00k8-0jeq"))
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.json as? [String: String], ["avatar": "frog-00k8-0jeq"])
        XCTAssertEqual(request.headers["Authorization"], "Bearer app-token")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.headers["Accept-Language"], "en")
    }

    func testAllThreeCanChangeAtOnce() async throws {
        server.on("PATCH /home/assistant", .status(200, #"{"name": "Juno", "tone": "playful", "avatar": null}"#))

        _ = try await client.change(AssistantChange(name: "Juno", tone: "playful", avatar: "bat-0000-zzzz"))

        XCTAssertEqual(server.requests.first?.json as? [String: String],
                       ["name": "Juno", "tone": "playful", "avatar": "bat-0000-zzzz"])
    }

    func testARefusalCarriesTheServersSentence() async {
        server.on("PATCH /home/assistant", .status(422, #"{"detail": "an assistant needs a name"}"#))
        let refused = await error()
        XCTAssertEqual(refused, .refused("an assistant needs a name"))
        XCTAssertEqual(refused?.sentence, "An assistant needs a name.")
    }

    func testARefusalWithoutASentenceSaysTheNumber() async {
        server.on("PATCH /home/assistant", .status(422, #"{"detail": [{"msg": "Input should be a string"}]}"#))
        let refused = await error()
        XCTAssertEqual(refused, .unexpected(422))
        XCTAssertEqual(refused?.sentence, "Marcel's server could not take this (error 422).")
    }

    func testAnOlderServerDoesNotKnowTheRequest() async {
        server.on("PATCH /home/assistant", .status(404, #"{"detail": "Not Found"}"#))
        let refused = await error()
        XCTAssertEqual(refused, .unexpected(404))
    }

    func testAPhoneTheServerNoLongerKnowsIsSignedOut() async {
        server.on("PATCH /home/assistant", .status(401))
        let refused = await error()
        XCTAssertEqual(refused, .signedOut)
    }

    func testWithoutATokenNothingIsSent() async throws {
        try tokens.delete()
        let refused = await error()
        XCTAssertEqual(refused, .signedOut)
        XCTAssertEqual(server.requests.count, 0)
    }

    func testNoConnectionIsOutOfReach() async {
        server.on("PATCH /home/assistant", .offline)
        let refused = await error()
        XCTAssertEqual(refused, .outOfReach)
        XCTAssertEqual(refused?.sentence, "Your family's Marcel at home is out of reach. Try again in a moment.")
    }

    func testAnAnswerThatCannotBeReadIsNotTakenForAChange() async {
        server.on("PATCH /home/assistant", .status(200, "<html>"))
        let refused = await error()
        XCTAssertEqual(refused, .unexpected(200))
    }

    // MARK: The introduction (MAR-6)

    func testTheIntroductionIsAskedForWithNoBody() async throws {
        server.on("POST /home/assistant/introduction", .status(201, #"{"id": "1.0", "role": "assistant"}"#))

        try await client.introduce()

        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.headers["Authorization"], "Bearer app-token")
        XCTAssertEqual(request.method, "POST")
        XCTAssertTrue(request.body?.isEmpty ?? true)
    }

    func testAnIntroductionWrittenBeforeIsNoError() async throws {
        server.on("POST /home/assistant/introduction", .status(204))
        try await client.introduce()
    }

    func testAnIntroductionThatCannotBeHadSaysWhy() async {
        for (answer, expected) in [(StubServer.Answer.status(401), AssistantError.signedOut),
                                   (.status(404, #"{"detail": "Not Found"}"#), .unexpected(404)),
                                   (.offline, .outOfReach)] {
            server = StubServer()
            server.on("POST /home/assistant/introduction", answer)
            do {
                try await client.introduce()
                XCTFail("\(expected) expected")
            } catch {
                XCTAssertEqual(error as? AssistantError, expected)
            }
        }
    }
}
