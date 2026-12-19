import AvatarKit
import Foundation
import MarcelCore
import SwiftUI
import XCTest

@testable import MarcelChat

/// Who this phone belongs to, from pairing to disconnecting, and how the parts of the app hear of a changed assistant.
@MainActor
final class PhoneModelTests: XCTestCase {
    private let link = "https://marcel.example.org/pair#code"
    private let frog = "frog-00k8-0jeq"
    private var transport: HandTransport!
    private var client: HandAssistant!
    private var connections: HandConnections!
    private var tokens: PhoneTokens!
    private var backends: PhoneBackends!
    private var unsent: MemoryUnsentStore!

    override func setUp() async throws {
        (transport, client, connections) = (HandTransport(), HandAssistant(), HandConnections())
        (tokens, backends, unsent) = (PhoneTokens(), PhoneBackends(), MemoryUnsentStore())
    }

    private func phone(answering assistant: Assistant? = .marcel, creates: Bool = false) -> PhoneModel {
        let pairing = Pairing(service: PhoneService(assistant: assistant), tokens: tokens, backends: backends)
        return PhoneModel(pairing: pairing, unsent: unsent, creates: creates,
                          transport: { [transport] _ in transport! }, connections: { [connections] _ in connections! },
                          assistant: { [client] _ in client! })
    }

    func testBeforePairingThereIsNoMemberAndTheAvatarIsThePinkGiraffe() {
        let phone = phone()
        XCTAssertNil(phone.member)
        XCTAssertEqual(phone.avatar, .pinkGiraffe)
        XCTAssertFalse(phone.signedOut)
    }

    func testANewMemberCreatesTheirMarcelAfterPairing() async throws {
        let phone = phone()
        try await phone.pair(link)
        XCTAssertNotNil(phone.member?.create)
        phone.member?.created()
        XCTAssertNil(phone.member?.create)
    }

    func testAMemberWhoHasAnAvatarGoesStraightToTheConversation() async throws {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        try await phone.pair(link)
        XCTAssertNotNil(phone.member)
        XCTAssertNil(phone.member?.create)
        XCTAssertEqual(phone.avatar.code, frog)
        XCTAssertEqual(phone.member?.connections.assistantName, "Juno")
    }

    func testAPhoneThatIsAlreadyPairedIsNotAskedAfterARestart() async throws {
        try await phone().pair(link)
        XCTAssertNil(phone().member?.create)
        XCTAssertNotNil(phone(creates: true).member?.create, "only for a screenshot")
    }

    func testARefusedLinkLeavesThePhoneUnpaired() async {
        let phone = phone()
        do {
            try await phone.pair("nonsense")
            XCTFail("it was accepted")
        } catch {}
        XCTAssertNil(phone.member)
    }

    func testASavedChangeIsSeenEverywhereAndAfterARestart() async throws {
        let phone = phone()
        try await phone.pair(link)
        let member = try XCTUnwrap(phone.member)
        member.yours.take(member.yours.others[0])
        _ = await member.yours.save(.avatar)
        member.yours.name = "Juno"
        _ = await member.yours.save(.name)

        XCTAssertEqual(phone.avatar, member.yours.avatar)
        XCTAssertEqual(member.chat.placeholder, "Message Juno…")
        XCTAssertEqual(member.connections.assistantName, "Juno")
        let restarted = self.phone()
        XCTAssertEqual(restarted.avatar, phone.avatar)
        XCTAssertEqual(restarted.member?.chat.assistantName, "Juno")
        XCTAssertEqual(restarted.member?.connections.assistantName, "Juno")
    }

    // MARK: Back from the background (MAR-67)

    /// The phases iOS really goes through, seen in the simulator: never straight from the background to the front.
    private let homeAndBack: [ScenePhase] = [.inactive, .background, .inactive, .active]

    private func pairedPhone() async throws -> PhoneModel {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        try await phone.pair(link)
        await go(phone, [.inactive, .active])
        return phone
    }

    private func go(_ phone: PhoneModel, _ phases: [ScenePhase]) async {
        for phase in phases { await phone.scene(phase)?.value }
    }

    func testComingBackFromTheHomeScreenShowsWhatWasAddedMeanwhile() async throws {
        let phone = try await pairedPhone()
        let note = ChatMessage(id: "01.0", author: .marcel, text: "The bins go out tonight.")
        transport.conversationIs([note])

        await go(phone, homeAndBack)

        XCTAssertEqual(phone.member?.chat.messages, [note])
        XCTAssertEqual(transport.conversationLoads, 1, "loaded once, not once for every phase")
    }

    func testComingBackAgainLoadsAgain() async throws {
        let phone = try await pairedPhone()
        await go(phone, homeAndBack + homeAndBack)
        XCTAssertEqual(transport.conversationLoads, 2)
    }

    func testStartingTheAppOrALookAtTheNotificationCentreLoadsNothing() async throws {
        let phone = try await pairedPhone()
        XCTAssertEqual(transport.conversationLoads, 0, "the screen loads it at the start, not this")

        await go(phone, [.inactive, .active])
        XCTAssertEqual(transport.conversationLoads, 0, "the notification centre, or Face ID asking")

        await go(phone, homeAndBack + [.inactive, .active])
        XCTAssertEqual(transport.conversationLoads, 1, "also after it was away once")
    }

    func testComingBackWithoutAPairedPhoneDoesNothing() async {
        await go(phone(), homeAndBack)
        XCTAssertEqual(transport.conversationLoads, 0)
    }

    /// Also while "Create your Marcel" shows: what the member then picks is compared with what the backend really has.
    func testAChangeFromAnotherPhoneReachesEveryPart() async throws {
        let phone = phone()
        try await phone.pair(link)
        let member = try XCTUnwrap(phone.member)
        transport.conversationIs([], assistant: Assistant(name: "Pip", tone: "warm", avatar: frog))

        await member.chat.reload()

        XCTAssertEqual(member.yours.assistant, Assistant(name: "Pip", tone: "warm", avatar: frog))
        XCTAssertEqual(member.connections.assistantName, "Pip")
        XCTAssertEqual(phone.avatar.code, frog)
        member.yours.tone = .plain
        _ = await member.yours.save(.tone)
        XCTAssertEqual(client.asked, [AssistantChange(tone: "plain")])
    }

    /// A load asked before a save answers after it, with the assistant as it was. The save is newer.
    func testALateLoadDoesNotUndoASave() async throws {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        try await phone.pair(link)
        let member = try XCTUnwrap(phone.member)
        transport.conversationIs([], assistant: Assistant(name: "Juno", avatar: frog))
        transport.whileLoading = { @MainActor in
            member.yours.name = "Pip"
            _ = await member.yours.save(.name)
        }

        await member.chat.reload()
        XCTAssertEqual(member.chat.assistantName, "Pip")

        transport.whileLoading = nil
        transport.conversationIs([], assistant: Assistant(name: "Max", avatar: frog))
        await member.chat.reload()
        XCTAssertEqual(member.chat.assistantName, "Max", "the next load counts again")
    }

    /// Whichever part hears first that the backend no longer knows this phone, on whichever screen.
    func testEveryPartCanSignThePhoneOut() async throws {
        for part in ["chat", "yours", "connections"] {
            let phone = phone()
            try await phone.pair(link)
            let member = try XCTUnwrap(phone.member)
            XCTAssertFalse(phone.signedOut)
            switch part {
            case "chat":
                transport.conversationFails(TransportError.signedOut)
                await member.chat.reload()
            case "yours":
                client.fails(.signedOut)
                _ = await member.yours.save(.avatar)
            default:
                connections.listFails(.signedOut)
                await member.connections.load()
            }
            XCTAssertTrue(phone.signedOut, part)
        }
    }

    func testDisconnectingForgetsThePairingAndTheUnsentMessages() async throws {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        try await phone.pair(link)
        unsent.save([UnsentMessage(text: "Hi", reason: "lost")])

        phone.forget()

        XCTAssertNil(phone.member)
        XCTAssertEqual(phone.avatar, .pinkGiraffe)
        XCTAssertEqual(unsent.load(), [])
        XCTAssertNil(try tokens.token())
        XCTAssertNil(self.phone().member, "nor after a restart")
    }

    // MARK: A kept message belongs to one member (MAR-98)

    func testAMessageStillBeingSentWhenThePhoneIsDisconnectedIsKeptForNobody() async throws {
        let phone = try await pairedPhone()
        let chat = try XCTUnwrap(phone.member?.chat)
        chat.draft = "Only for my own Marcel"
        let turn = chat.send()
        XCTAssertEqual(unsent.load().count, 1)
        for _ in 0..<2000 where transport.sent.isEmpty { try await Task.sleep(for: .milliseconds(1)) }
        XCTAssertEqual(transport.sent, ["Only for my own Marcel"])

        phone.forget()
        await turn?.value
        XCTAssertTrue(transport.letGo)
        XCTAssertEqual(unsent.load(), [], "also when the sending ends after it")

        try await phone.pair(link)
        XCTAssertEqual(phone.member?.chat.unsent, [])
    }

    func testALoadThatAnswersAfterDisconnectingWritesNothingBack() async throws {
        let sent = [UnsentMessage(id: "1", text: "One", reason: "r"), UnsentMessage(id: "2", text: "Two", reason: "r")]
        _ = try await pairedPhone()
        unsent.save(sent)
        let restarted = phone()
        let chat = try XCTUnwrap(restarted.member?.chat)
        XCTAssertEqual(chat.unsent, sent)
        transport.conversationIs([ChatMessage(id: "1", author: .member, text: "One")])
        transport.whileLoading = { @MainActor in restarted.forget() }

        await chat.reload()

        XCTAssertEqual(unsent.load(), [])
    }

    /// As on a phone put back from a backup: the messages came along, the sign-in did not.
    func testAMessageLeftFromAnEarlierPairingDoesNotGoToTheNextMember() async throws {
        unsent.save([UnsentMessage(text: "Only for my own Marcel", reason: "lost")])
        let phone = phone()

        try await phone.pair(link)

        XCTAssertEqual(phone.member?.chat.unsent, [])
        XCTAssertEqual(unsent.load(), [])
    }
}

private struct PhoneService: PairingService {
    var assistant: Assistant?
    func answer(for link: PairingLink) async throws -> PairingAnswer { PairingAnswer(token: "t", assistant: assistant) }
}

private final class PhoneTokens: TokenStore, @unchecked Sendable {
    private var kept: String?
    func token() throws -> String? { kept }
    func save(_ token: String) throws { kept = token }
    func delete() throws { kept = nil }
}

private final class PhoneBackends: PairedBackendStore, @unchecked Sendable {
    private var kept: PairedBackend?
    func load() -> PairedBackend? { kept }
    func save(_ backend: PairedBackend) throws { kept = backend }
    func clear() { kept = nil }
}
