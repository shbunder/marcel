import AvatarKit
import MarcelCore
import XCTest

@testable import MarcelChat

/// The member's side chats as the app keeps them: the list, starting one, and each side chat's own conversation, which
/// is kept while the app runs and never shows in the main conversation (ADR-025).
@MainActor
final class SideChatsModelTests: XCTestCase {
    /// A list that answers what the test says, and starts chats with the ids the test gives.
    final class FakeSideChats: SideChatsClient, @unchecked Sendable {
        var chats: [SideChat] = []
        var failure: TransportError?
        private var made = 0

        func list() async throws -> [SideChat] {
            if let failure { throw failure }
            return chats
        }

        func start() async throws -> SideChat {
            if let failure { throw failure }
            made += 1
            let chat = SideChat(id: "new-\(made)", title: nil)
            chats.insert(chat, at: 0)
            return chat
        }

        /// The side chats the backend has deleted, in order.
        var deleted: [String] = []
        var failDelete: TransportError?
        /// The answers that reached the main conversation: (text, side chat id).
        var sent: [(text: String, from: String)] = []
        /// When set, the next send reaches the backend but its answer is lost: the phone gets "unreachable".
        var loseNextAnswer = false

        func delete(_ id: String) async throws {
            if let failDelete { throw failDelete }
            deleted.append(id)
            chats.removeAll { $0.id == id }
        }

        func sendToConversation(_ text: String, from id: String) async throws {
            if let failure { throw failure }
            sent.append((text, id))
            if loseNextAnswer {
                loseNextAnswer = false
                throw TransportError.unreachable
            }
        }

        func sentToConversation(from id: String) async throws -> [String] {
            if let failure { throw failure }
            return sent.filter { $0.from == id }.map(\.text)
        }
    }

    private var client: FakeSideChats!
    private var made: [String] = []
    private var sides: SideChatsModel!

    override func setUp() async throws {
        client = FakeSideChats()
        made = []
        sides = SideChatsModel(client: client) { [unowned self] chat in
            made.append(chat.id)
            return ChatModel(transport: CannedTransport(thinking: .zero, between: .zero), unsent: MemoryUnsentStore())
        }
    }

    func testTheListShowsTheChatsTheBackendGivesInItsOrder() async {
        client.chats = [SideChat(id: "b", title: "Trip to Ghent"), SideChat(id: "a", title: nil)]

        await sides.reload()

        XCTAssertEqual(sides.chats, client.chats)
        XCTAssertNil(sides.problem)
    }

    func testAListThatCannotBeLoadedSaysSo() async {
        client.chats = [SideChat(id: "a", title: "Old")]
        await sides.reload()
        client.failure = .unreachable

        await sides.reload()

        XCTAssertEqual(sides.problem, TransportError.unreachable.sentence(assistant: Assistant.marcel.name))
    }

    func testStartingAChatPutsItFirstAndGivesItBack() async throws {
        client.chats = [SideChat(id: "a", title: "Old")]
        await sides.reload()

        let started = await sides.start()

        XCTAssertEqual(started, SideChat(id: "new-1", title: nil))
        XCTAssertEqual(sides.chats.map(\.id), ["new-1", "a"])
    }

    func testStartingAChatThatFailsGivesNothingAndSaysWhy() async {
        client.failure = .refused(500)

        let started = await sides.start()

        XCTAssertNil(started)
        XCTAssertNotNil(sides.problem)
    }

    func testOpeningAChatTwiceGivesTheSameConversationAsItWasLeft() {
        let first = sides.chat(SideChat(id: "a", title: nil))
        let again = sides.chat(SideChat(id: "a", title: nil))
        let other = sides.chat(SideChat(id: "b", title: nil))

        XCTAssertTrue(first === again, "a side chat keeps what was said while the app runs")
        XCTAssertFalse(first === other)
        XCTAssertEqual(made, ["a", "b"], "each side chat is made once")
    }

    /// MAR-346 (was MAR-353): the backend names a new side chat after its first message. Once the first answer is in,
    /// the side chat as the app shows it has that name, without going back to the list first.
    func testANewSideChatHasTheTitleTheBackendGaveItOnceTheFirstAnswerIsIn() async throws {
        let begun = await sides.start()
        let started = try XCTUnwrap(begun)
        XCTAssertNil(sides.current(started).title)
        // As the backend does it: named after the first words, while the first turn runs.
        client.chats[0].title = "A quick question"
        let side = sides.chat(started)

        side.draft = "A quick question"
        _ = side.send()
        for _ in 0..<2000 where sides.current(started).title == nil {
            try await Task.sleep(for: .milliseconds(1))
        }

        XCTAssertEqual(sides.current(started).title, "A quick question")
        XCTAssertEqual(sides.chats.first?.title, "A quick question", "the list has learned it too")
    }

    func testASideChatNotInTheListIsShownAsItWasOpened() {
        let gone = SideChat(id: "gone", title: "Old plan")
        XCTAssertEqual(sides.current(gone), gone)
    }

    // MARK: Deleting, with "Undo"

    func testDeletingHidesTheChatAndUndoBringsItBackWhereItWas() async {
        client.chats = [SideChat(id: "a", title: "First"), SideChat(id: "b", title: "Second")]
        await sides.reload()

        await sides.delete(SideChat(id: "a", title: "First"))

        XCTAssertEqual(sides.chats.map(\.id), ["b"], "gone from the list at once")
        XCTAssertEqual(sides.pendingDeletion, SideChat(id: "a", title: "First"), "the Undo offer names it")
        XCTAssertEqual(client.deleted, [], "the backend is not asked yet, so Undo can still undo it")

        sides.undoDelete()

        XCTAssertEqual(sides.chats, [SideChat(id: "a", title: "First"), SideChat(id: "b", title: "Second")])
        XCTAssertNil(sides.pendingDeletion)
        await sides.commitDeletion()
        XCTAssertEqual(client.deleted, [], "an undone deletion is never sent")
    }

    func testReloadingTheListWhileADeletionWaitsDoesNotBringTheChatBack() async {
        client.chats = [SideChat(id: "a", title: "First"), SideChat(id: "b", title: nil)]
        await sides.reload()
        await sides.delete(SideChat(id: "a", title: "First"))

        await sides.reload()

        XCTAssertEqual(sides.chats.map(\.id), ["b"], "the backend still has it until Undo has had its time")
        XCTAssertEqual(sides.pendingDeletion?.id, "a")
    }

    func testTheDeletionReachesTheBackendWhenItIsCommitted() async {
        client.chats = [SideChat(id: "a", title: "First")]
        await sides.reload()
        await sides.delete(SideChat(id: "a", title: "First"))

        await sides.commitDeletion()

        XCTAssertEqual(client.deleted, ["a"])
        XCTAssertNil(sides.pendingDeletion)
        XCTAssertEqual(sides.chats, [])
    }

    func testAnotherDeletionCommitsTheOneBeforeIt() async {
        client.chats = [SideChat(id: "a", title: nil), SideChat(id: "b", title: nil)]
        await sides.reload()
        await sides.delete(SideChat(id: "a", title: nil))

        await sides.delete(SideChat(id: "b", title: nil))

        XCTAssertEqual(client.deleted, ["a"], "only one deletion waits for Undo at a time")
        XCTAssertEqual(sides.pendingDeletion?.id, "b")
    }

    func testAFailedDeletionPutsTheChatBackAndSaysWhy() async {
        client.chats = [SideChat(id: "a", title: "First")]
        await sides.reload()
        await sides.delete(SideChat(id: "a", title: "First"))
        client.failDelete = .unreachable

        await sides.commitDeletion()

        XCTAssertEqual(sides.chats.map(\.id), ["a"], "a chat the backend kept is shown again")
        XCTAssertEqual(sides.problem, TransportError.unreachable.sentence(assistant: Assistant.marcel.name))
    }

    func testGoingToTheBackgroundCommitsAPendingDeletion() async {
        client.chats = [SideChat(id: "a", title: nil)]
        await sides.reload()
        await sides.delete(SideChat(id: "a", title: nil))

        await sides.wentAway()

        XCTAssertEqual(client.deleted, ["a"], "a restart after this finds the chat deleted, as the member left it")
    }

    // MARK: A note in the main conversation opens its side chat

    func testANoteOpensItsSideChatOnlyWhileTheChatExists() async {
        client.chats = [SideChat(id: "a", title: "Plan the week")]

        let open = await sides.sideChat(withId: "a")
        XCTAssertEqual(open, SideChat(id: "a", title: "Plan the week"))

        await sides.delete(SideChat(id: "a", title: "Plan the week"))
        await sides.commitDeletion()

        let gone = await sides.sideChat(withId: "a")
        XCTAssertNil(gone, "a deleted side chat is not opened; the note stays and opens nothing")
    }

    // MARK: Sending an answer to the conversation

    func testAnAnswerIsSentOnceWithTheSideChatsIdEvenWhenTheReplyWasLost() async {
        client.loseNextAnswer = true
        let chat = SideChat(id: "a", title: "Plan the week")
        let row = ChatMessage(id: "m1", author: .marcel, text: "Use the blue plan.")

        await sides.sendAnswer(row, from: chat)
        XCTAssertEqual(sides.sendState(of: row, in: chat),
                       .failed(TransportError.unreachable.sentence(assistant: Assistant.marcel.name)))

        await sides.sendAnswer(row, from: chat)

        XCTAssertEqual(sides.sendState(of: row, in: chat), .sent)
        XCTAssertEqual(client.sent.map(\.text), ["Use the blue plan."], "Try again finds it there and does not send it twice")
    }

    func testASentAnswerTellsTheConversationToLoadAgain() async {
        var told = 0
        sides.answerSent = { told += 1 }
        let chat = SideChat(id: "a", title: nil)

        await sides.sendAnswer(ChatMessage(id: "m1", author: .marcel, text: "Done."), from: chat)

        XCTAssertEqual(told, 1, "the main conversation shows the note only once it has loaded again")
    }

    func testAnAnswerSentAgainAfterSuccessIsNotSentAgain() async {
        let chat = SideChat(id: "a", title: nil)
        let row = ChatMessage(id: "m1", author: .marcel, text: "Done.")

        await sides.sendAnswer(row, from: chat)
        await sides.sendAnswer(row, from: chat)

        XCTAssertEqual(client.sent.count, 1)
        XCTAssertEqual(sides.sendState(of: row, in: chat), .sent)
    }

    /// The side chat loads again after a broken connection, and its answer comes back as a row with another id: it is
    /// still the answer that was sent, and says so (SIDE-1b).
    func testASentAnswerStaysSentWhenItsRowComesBackWithAnotherId() async {
        let chat = SideChat(id: "a", title: nil)
        await sides.sendAnswer(ChatMessage(id: "streamed", author: .marcel, text: "Done."), from: chat)

        let loadedAgain = ChatMessage(id: "from-history", author: .marcel, text: "Done.")
        XCTAssertEqual(sides.sendState(of: loadedAgain, in: chat), .sent)
        XCTAssertNil(sides.sendState(of: loadedAgain, in: SideChat(id: "b", title: nil)), "another side chat's answer")
        XCTAssertNil(sides.sendState(of: ChatMessage(id: "x", author: .marcel, text: "Other."), in: chat))
    }

    func testWhatIsSaidInASideChatDoesNotAppearInTheMainConversation() async throws {
        let main = ChatModel(transport: CannedTransport(thinking: .zero, between: .zero), unsent: MemoryUnsentStore())
        let side = sides.chat(SideChat(id: "a", title: nil))

        side.draft = "A quick question"
        _ = side.send()
        for _ in 0..<2000 where !side.messages.contains(where: { $0.author == .marcel }) {
            try await Task.sleep(for: .milliseconds(1))
        }

        XCTAssertEqual(side.messages.first?.text, "A quick question")
        XCTAssertEqual(side.messages.last?.author, .marcel, "Marcel answered in the side chat")
        XCTAssertEqual(main.messages, [])
    }
}
