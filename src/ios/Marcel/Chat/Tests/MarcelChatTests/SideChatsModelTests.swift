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
