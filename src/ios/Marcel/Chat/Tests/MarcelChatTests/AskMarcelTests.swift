import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// "Ask Marcel" from Siri, Shortcuts or the Action button (MAR-235): what was said waits in the inbox until the
/// conversation shows, then stands in the message box, ready to send. Nothing is sent by itself.
@MainActor
final class AskMarcelTests: XCTestCase {
    private var model: ChatModel!
    private var transport: HandTransport!

    override func setUp() async throws {
        transport = HandTransport()
        model = ChatModel(transport: transport, unsent: MemoryUnsentStore())
    }

    func testWhatWasSaidStandsInTheMessageBoxAndIsNotSent() {
        let inbox = AskInbox()
        inbox.ask("What is for dinner tonight?")

        XCTAssertTrue(inbox.deliver(to: model))

        XCTAssertEqual(model.draft, "What is for dinner tonight?")
        XCTAssertTrue(model.messages.isEmpty, "nothing is sent until the member taps send")
        XCTAssertTrue(transport.sent.isEmpty)
        XCTAssertTrue(model.canSend)
    }

    func testTheWordsAreDeliveredOnce() {
        let inbox = AskInbox()
        inbox.ask("Buy milk")
        XCTAssertTrue(inbox.deliver(to: model))
        model.draft = ""

        XCTAssertFalse(inbox.deliver(to: model))
        XCTAssertNil(inbox.asked)
        XCTAssertEqual(model.draft, "")
    }

    func testAnEmptyInboxLeavesTheMessageBoxAlone() {
        model.draft = "Half a thought"
        XCTAssertFalse(AskInbox().deliver(to: model))
        XCTAssertEqual(model.draft, "Half a thought")
    }

    func testSpaceAroundTheSpokenWordsIsDropped() {
        let inbox = AskInbox()
        inbox.ask("  Call the plumber \n")
        inbox.deliver(to: model)
        XCTAssertEqual(model.draft, "Call the plumber")
    }

    func testNothingSpokenIsNotAQuestion() {
        let inbox = AskInbox()
        inbox.ask("   ")
        XCTAssertNil(inbox.asked)
        XCTAssertFalse(inbox.deliver(to: model))
    }

    func testWhatWasAlreadyTypedIsKeptAndTheSpokenWordsComeAfterIt() {
        model.draft = "Remind me"
        let inbox = AskInbox()
        inbox.ask("to call Anna")
        inbox.deliver(to: model)
        XCTAssertEqual(model.draft, "Remind me\nto call Anna")
    }

    func testTheNewestQuestionWinsWhenTwoArriveBeforeTheConversationShows() {
        let inbox = AskInbox()
        inbox.ask("First")
        inbox.ask("Second")
        inbox.deliver(to: model)
        XCTAssertEqual(model.draft, "Second")
    }

    func testTheAppSharesOneInbox() {
        XCTAssertTrue(AskInbox.shared === AskInbox.shared)
    }

    // MARK: The conversation on screen

    func testTheConversationTakesWhatWasSaidWhenItShowsAndWhileItIsOpen() async {
        let inbox = AskInbox()
        inbox.ask("What is on tomorrow?")
        let yours = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.rootViewController = UIHostingController(rootView: ChatScreen(model: model, yours: yours, inbox: inbox))
        window.makeKeyAndVisible()
        defer { window.isHidden = true }

        await until("the words left before it opened are in the box") { model.draft == "What is on tomorrow?" }
        XCTAssertNil(inbox.asked)

        model.draft = ""
        inbox.ask("And the day after?")
        await until("the words said while it is open are in the box") { model.draft == "And the day after?" }
        XCTAssertTrue(transport.sent.isEmpty, "nothing is sent by itself")
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }
}
