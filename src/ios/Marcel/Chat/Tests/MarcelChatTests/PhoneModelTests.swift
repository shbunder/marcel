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
    private let frog = "frog"
    private var service: PhoneService!
    private var transport: HandTransport!
    private var client: HandAssistant!
    private var connections: HandConnections!
    private var tokens: PhoneTokens!
    private var backends: PhoneBackends!
    private var unsent: MemoryUnsentStore!
    private var sideUnsent: MemorySideUnsentStores!

    override func setUp() async throws {
        (transport, client, connections) = (HandTransport(), HandAssistant(), HandConnections())
        (tokens, backends, unsent) = (PhoneTokens(), PhoneBackends(), MemoryUnsentStore())
        sideUnsent = MemorySideUnsentStores()
    }

    private var server: HandServer!

    private func phone(answering assistant: Assistant? = .marcel, creates: Bool = false) -> PhoneModel {
        service = PhoneService(assistant: assistant)
        let pairing = Pairing(service: service, tokens: tokens, backends: backends)
        server = HandServer()
        return PhoneModel(pairing: pairing, unsent: unsent, creates: creates,
                          transport: { [transport] _ in transport! }, connections: { [connections] _ in connections! },
                          assistant: { [client] _ in client! }, sideUnsent: sideUnsent,
                          disconnecting: { [server] _ in server! })
    }

    // MARK: A side chat's kept messages belong to that side chat (ADR-025)

    func testASideChatKeepsItsOwnUnsentMessagesAndDisconnectingForgetsThem() async throws {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        try await phone.pair(link)
        let side = SideChat(id: "side-a", title: nil)
        sideUnsent.store(for: side.id).save([UnsentMessage(text: "Side words", reason: "lost")])

        XCTAssertEqual(phone.member?.sides.chat(side).unsent.map(\.text), ["Side words"])
        XCTAssertEqual(phone.member?.sides.chat(SideChat(id: "side-b", title: nil)).unsent, [])

        phone.forget()

        XCTAssertEqual(sideUnsent.store(for: side.id).load(), [])
    }

    func testPairingForgetsTheSideChatMessagesOfAnEarlierPairing() async throws {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        sideUnsent.store(for: "side-a").save([UnsentMessage(text: "Earlier", reason: "lost")])

        try await phone.pair(link)

        XCTAssertEqual(sideUnsent.store(for: "side-a").load(), [])
    }

    func testBeforePairingThereIsNoMemberAndTheAvatarIsTheStandIn() {
        let phone = phone()
        XCTAssertNil(phone.member)
        XCTAssertEqual(phone.avatar, .standIn)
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
        member.yours.choose(AvatarLook(code: "owl")!)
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
                member.yours.choose(AvatarLook(code: "owl")!)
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
        XCTAssertEqual(phone.avatar, .standIn)
        XCTAssertEqual(unsent.load(), [])
        XCTAssertNil(try tokens.token())
        XCTAssertNil(self.phone().member, "nor after a restart")
    }

    // MARK: Disconnect tells the home server (MAR-261)

    func testDisconnectingTellsTheServerWithTheTokenThePhoneHad() async throws {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        try await phone.pair(link)
        let token = try XCTUnwrap(try tokens.token())
        unsent.save([UnsentMessage(text: "Hi", reason: "lost")])

        await phone.disconnect()

        XCTAssertEqual(server.told, [token])
        XCTAssertNil(phone.member)
        XCTAssertEqual(unsent.load(), [])
        XCTAssertNil(try tokens.token())
        XCTAssertFalse(phone.serverNotTold, "nothing to say on screen")
    }

    func testWithTheServerOutOfReachThePhoneDisconnectsAnywayAndSaysSo() async throws {
        let phone = phone()
        try await phone.pair(link)
        server.reachable = false

        await phone.disconnect()

        XCTAssertEqual(server.told.count, 1)
        XCTAssertNil(phone.member)
        XCTAssertNil(try tokens.token())
        XCTAssertNil(self.phone().member, "nor after a restart")
        XCTAssertTrue(phone.serverNotTold)

        try await phone.pair(link)
        XCTAssertFalse(phone.serverNotTold, "a new pairing is not the one the server was not told of")
    }

    func testThePhoneIsForgottenBeforeTheServerAnswers() async throws {
        let phone = phone()
        try await phone.pair(link)
        server.waits = true

        let disconnecting = Task { await phone.disconnect() }
        for _ in 0..<2000 where server.told.isEmpty { try await Task.sleep(for: .milliseconds(1)) }
        XCTAssertNil(phone.member)
        XCTAssertNil(try tokens.token())
        server.reachable = false
        server.waits = false
        await disconnecting.value
        XCTAssertTrue(phone.serverNotTold)
    }

    func testAPhonePairedAgainBeforeTheServerAnswersSaysNothingOfTheOldOne() async throws {
        let phone = phone()
        try await phone.pair(link)
        server.reachable = false
        server.waits = true

        let disconnecting = Task { await phone.disconnect() }
        for _ in 0..<2000 where server.told.isEmpty { try await Task.sleep(for: .milliseconds(1)) }
        try await phone.pair(link)
        server.waits = false
        await disconnecting.value

        XCTAssertNotNil(phone.member)
        XCTAssertFalse(phone.serverNotTold)
    }

    // MARK: A Keychain error or a refusal keeps the unsent messages (MAR-205)

    private let mine = UnsentMessage(id: "u1", text: "Only for my own Marcel", reason: "lost")

    /// Ben's phone, paired, with one message he wrote that Marcel did not answer.
    private func bensPhoneWithAnUnsentMessage() async throws -> PhoneModel {
        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        service.member = "ben"
        try await phone.pair(link)
        unsent.save([mine])
        // After a restart; the backend still pairs Ben.
        let restarted = self.phone(answering: Assistant(name: "Juno", avatar: frog))
        service.member = "ben"
        return restarted
    }

    func testAKeychainThatCannotBeReadKeepsThePairingAndTheMessagesAndIsTriedAgain() async throws {
        _ = try await bensPhoneWithAnUnsentMessage()
        tokens.unreadable = true

        let phone = phone(answering: Assistant(name: "Juno", avatar: frog))
        let chat = try XCTUnwrap(phone.member?.chat, "still paired after a restart with the Keychain locked")
        transport.conversationFails(TransportError.tokenUnreadable)
        await chat.reload()

        XCTAssertFalse(phone.signedOut)
        XCTAssertEqual(chat.status, .outOfReach, "tried again later")
        XCTAssertEqual(chat.unsent.map(\.text), [mine.text])
        tokens.unreadable = false
        XCTAssertEqual(try tokens.token(), "t")
    }

    func testARefusalUnpairsThePhoneSaysWhyAndKeepsTheMessages() async throws {
        let phone = try await bensPhoneWithAnUnsentMessage()
        transport.conversationFails(TransportError.signedOut)
        await phone.member?.chat.reload()
        XCTAssertTrue(phone.signedOut)

        phone.refused()

        XCTAssertNil(phone.member)
        XCTAssertTrue(phone.noLongerConnected)
        XCTAssertNil(try tokens.token())
        XCTAssertNil(backends.load())
        XCTAssertTrue(transport.copyIsForgotten, "the copy of the conversation goes")
        XCTAssertEqual(unsent.load().map(\.text), [mine.text], "kept, for Ben only")
        XCTAssertNil(self.phone().member, "nor paired after a restart")
    }

    func testTheSameMemberPairingAgainGetsTheirMessagesBack() async throws {
        let phone = try await bensPhoneWithAnUnsentMessage()
        phone.refused()

        try await phone.pair(link)

        XCTAssertFalse(phone.noLongerConnected)
        XCTAssertEqual(phone.member?.chat.unsent.map(\.text), [mine.text])
        XCTAssertEqual(self.phone().member?.chat.unsent.map(\.text), [mine.text], "and after a restart")
    }

    func testAnotherMemberPairingOnThePhoneNeverSeesTheMessages() async throws {
        let phone = try await bensPhoneWithAnUnsentMessage()
        phone.refused()
        service.member = "ann"

        try await phone.pair(link)

        XCTAssertEqual(phone.member?.chat.unsent, [])
        XCTAssertEqual(unsent.load(), [], "gone from the phone")
        service.member = "ben"
        phone.forget()
        try await phone.pair(link)
        XCTAssertEqual(phone.member?.chat.unsent, [], "not back for Ben either")
    }

    func testDisconnectingStillForgetsTheMessages() async throws {
        let phone = try await bensPhoneWithAnUnsentMessage()

        await phone.disconnect()
        try await phone.pair(link)

        XCTAssertEqual(phone.member?.chat.unsent, [])
        XCTAssertFalse(phone.noLongerConnected)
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
        XCTAssertEqual(chat.unsent.map(\.id), sent.map(\.id))
        XCTAssertEqual(chat.unsent.map(\.text), sent.map(\.text))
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

    // MARK: An answer that arrives after disconnecting (MAR-117)

    private let pip = Assistant(name: "Pip", tone: "warm", avatar: "duck")

    /// Disconnects the phone and pairs it with the next member, whose assistant is Pip.
    private func handOver(_ phone: PhoneModel) async {
        phone.forget()
        service.assistant = pip
        do { try await phone.pair(link) } catch { XCTFail("not paired: \(error)") }
    }

    /// Nothing of the member before shows or is kept, now or after a restart.
    private func assertOnlyTheNextMember(_ phone: PhoneModel, file: StaticString = #filePath, line: UInt = #line) {
        for (when, phone) in [("now", phone), ("after a restart", self.phone())] {
            XCTAssertEqual(phone.member?.chat.assistant, pip, when, file: file, line: line)
            XCTAssertEqual(phone.member?.yours.assistant, pip, when, file: file, line: line)
            XCTAssertEqual(phone.member?.connections.assistantName, "Pip", when, file: file, line: line)
            XCTAssertEqual(phone.avatar, pip.look, when, file: file, line: line)
            XCTAssertEqual(phone.member?.chat.messages, [], when, file: file, line: line)
            XCTAssertEqual(phone.member?.chat.unsent, [], when, file: file, line: line)
            XCTAssertEqual(phone.member?.chat.status, .here, when, file: file, line: line)
            XCTAssertFalse(phone.signedOut, when, file: file, line: line)
        }
        XCTAssertEqual(backends.load()?.assistant, pip, file: file, line: line)
        XCTAssertEqual(unsent.load(), [], file: file, line: line)
        XCTAssertEqual(transport.seen, [], "said about the next member's reply", file: file, line: line)
    }

    func testALoadThatAnswersAfterDisconnectingChangesNothingOfTheNextPairing() async throws {
        let phone = try await pairedPhone()
        let chat = try XCTUnwrap(phone.member?.chat)
        // Marcel is still answering: following that would ask with the next member's sign-in.
        transport.conversationIs([ChatMessage(id: "1", author: .member, text: "Mine")], running: true,
                                 assistant: Assistant(name: "Juno", avatar: frog))
        transport.whileLoading = { @MainActor in await self.handOver(phone) }

        await chat.reload()

        assertOnlyTheNextMember(phone)
        XCTAssertEqual(transport.follows, 0)
        XCTAssertEqual(transport.conversationLoads, 1)
    }

    func testALoadRefusedAfterDisconnectingDoesNotSignTheNextMemberOut() async throws {
        let phone = try await pairedPhone()
        let chat = try XCTUnwrap(phone.member?.chat)
        transport.conversationFails(TransportError.signedOut)
        transport.whileLoading = { @MainActor in await self.handOver(phone) }

        await chat.reload()

        assertOnlyTheNextMember(phone)
    }

    func testAMessageLookedUpWhileDisconnectingChangesNothingOfTheNextPairing() async throws {
        _ = try await pairedPhone()
        unsent.save([UnsentMessage(id: "1", text: "Mine", reason: "r")])
        let phone = phone()
        let chat = try XCTUnwrap(phone.member?.chat)
        transport.conversationIs([], assistant: Assistant(name: "Juno", avatar: frog))
        transport.furtherBack = ["1"]
        transport.whileLookingUp = { @MainActor in await self.handOver(phone) }

        await chat.reload()

        XCTAssertEqual(chat.unsent.map(\.id), ["1"], "the late answer is not used at all")
        assertOnlyTheNextMember(phone)
    }

    func testAMessageIsNotLookedUpWithTheNextMembersSignIn() async throws {
        _ = try await pairedPhone()
        unsent.save([UnsentMessage(id: "1", text: "Mine", reason: "r")])
        let phone = phone()
        let chat = try XCTUnwrap(phone.member?.chat)
        transport.whileLoading = { @MainActor in await self.handOver(phone) }
        transport.whileLookingUp = { XCTFail("looked up") }

        await chat.reload()

        assertOnlyTheNextMember(phone)
    }

    func testAChangeSavedAfterDisconnectingChangesNothingOfTheNextPairing() async throws {
        for part in YourMarcelModel.Part.allCases {
            let phone = try await pairedPhone()
            let yours = try XCTUnwrap(phone.member?.yours)
            (yours.name, yours.tone) = ("Max", .playful)
            yours.choose(AvatarLook(code: "owl")!)
            let asked = client.asked.count
            client.hold()
            let saving = Task { await yours.save(part) }
            for _ in 0..<2000 where client.asked.count == asked { try await Task.sleep(for: .milliseconds(1)) }
            XCTAssertEqual(client.asked.count, asked + 1)

            await handOver(phone)
            client.release()
            _ = await saving.value

            assertOnlyTheNextMember(phone)
        }
    }

    func testAReplyThatArrivesAfterDisconnectingChangesNothingOfTheNextPairing() async throws {
        let phone = try await pairedPhone()
        let chat = try XCTUnwrap(phone.member?.chat)
        chat.draft = "Mine"
        let turn = chat.send()
        for _ in 0..<2000 where transport.sent.isEmpty { try await Task.sleep(for: .milliseconds(1)) }
        transport.say("Only for")
        for _ in 0..<2000 where chat.messages.count < 2 { try await Task.sleep(for: .milliseconds(1)) }

        await handOver(phone)
        transport.say(" you.")
        transport.finish()
        await turn?.value

        assertOnlyTheNextMember(phone)
        XCTAssertEqual(transport.conversationLoads, 0)
    }

    func testAFollowedReplyStopsWithThePairing() async throws {
        let phone = try await pairedPhone()
        let chat = try XCTUnwrap(phone.member?.chat)
        var half = Reply()
        half.apply(.runStarted(runId: "r"))
        half.apply(.text(messageId: "m", delta: "Only for"))
        transport.latestTurnIs([.reply(half)])
        transport.followingHangs = true
        transport.conversationIs([], running: true)
        let load = Task { await chat.reload() }
        for _ in 0..<2000 where chat.messages.isEmpty { try await Task.sleep(for: .milliseconds(1)) }

        await handOver(phone)
        await load.value

        XCTAssertTrue(transport.letGo)
        assertOnlyTheNextMember(phone)
        XCTAssertEqual(transport.conversationLoads, 1)
    }

    func testConnectionsListedAfterDisconnectingAreNotTheNextMembers() async throws {
        let phone = try await pairedPhone()
        let old = try XCTUnwrap(phone.member?.connections)
        connections.listIs([Sample.vault])
        connections.whileListing = { @MainActor in await self.handOver(phone) }

        await old.load()

        XCTAssertEqual(phone.member?.connections.connections, [])
        assertOnlyTheNextMember(phone)
    }
}

private final class PhoneService: PairingService, @unchecked Sendable {
    /// What the next pairing is told.
    var assistant: Assistant?
    /// The member the next pairing is for; nil as from an older backend.
    var member: String?
    init(assistant: Assistant?) { self.assistant = assistant }
    func answer(for link: PairingLink) async throws -> PairingAnswer {
        PairingAnswer(token: "t", assistant: assistant, member: member)
    }
}

private final class PhoneTokens: TokenStore, @unchecked Sendable {
    private var kept: String?
    /// The Keychain cannot be read just now: locked, or busy (MAR-205).
    var unreadable = false
    func token() throws -> String? {
        if unreadable { throw TokenUnreadable() }
        return kept
    }
    func save(_ token: String) throws { kept = token }
    func delete() throws { kept = nil }
}

private final class PhoneBackends: PairedBackendStore, @unchecked Sendable {
    private var kept: PairedBackend?
    func load() -> PairedBackend? { kept }
    func save(_ backend: PairedBackend) throws { kept = backend }
    func clear() { kept = nil }
}

/// The home server as Disconnect tells it (MAR-261): the tokens it was told of, reachable or not.
private final class HandServer: DisconnectTelling, @unchecked Sendable {
    private let lock = NSLock()
    private var heard: [String] = []
    private var isReachable = true
    private var isWaiting = false

    var told: [String] { lock.withLock { heard } }
    var reachable: Bool {
        get { lock.withLock { isReachable } }
        set { lock.withLock { isReachable = newValue } }
    }
    /// While true, the answer does not come.
    var waits: Bool {
        get { lock.withLock { isWaiting } }
        set { lock.withLock { isWaiting = newValue } }
    }

    func disconnect(token: String) async -> Bool {
        lock.withLock { heard.append(token) }
        while waits { try? await Task.sleep(for: .milliseconds(1)) }
        return reachable
    }
}
