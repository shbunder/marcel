import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// Where the conversation stands as it grows (MAR-100): the real screen in a real window, moved as a member moves it.
@MainActor
final class ChatScrollTests: XCTestCase {
    private var transport: HandTransport!
    private var model: ChatModel!
    private var window: UIWindow!
    private var feed: UIScrollView!

    private let old = (1...12).map {
        ChatMessage(id: "old\($0)", author: $0.isMultiple(of: 2) ? .marcel : .member,
                    text: "Message \($0). " + String(repeating: "Some words to fill the line. ", count: 6))
    }

    override func tearDown() {
        window?.isHidden = true
        window = nil
    }

    /// Opens the conversation, which loads the old messages, as when the app starts.
    private func open() async throws {
        transport = HandTransport()
        transport.conversationIs(old)
        model = ChatModel(transport: transport)
        let yours = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        let host = UIHostingController(rootView: ChatScreen(model: model, yours: yours))
        window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 800))
        window.rootViewController = host
        window.makeKeyAndVisible()
        await settle()
        await model.reload()
        await settle()
        feed = try XCTUnwrap(scrollViews(in: host.view).max { $0.contentSize.height < $1.contentSize.height })
        XCTAssertGreaterThan(feed.contentSize.height, 1000, "the conversation is longer than the screen")
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
    }

    private func settle() async { try? await Task.sleep(for: .milliseconds(150)) }

    /// How much of the conversation is below what is on screen.
    private var below: CGFloat {
        feed.contentSize.height + feed.adjustedContentInset.bottom - feed.bounds.maxY
    }

    private func scroll(to y: CGFloat) async {
        feed.setContentOffset(CGPoint(x: 0, y: y), animated: false)
        await settle()
    }

    private func sendAndHearALongAnswer() async {
        model.draft = "Tell me"
        model.send()
        transport.start()
        await sayMore()
    }

    private func sayMore() async {
        for _ in 1...4 {
            transport.say(String(repeating: "New words of the answer. ", count: 12))
            await settle()
        }
    }

    /// The end is in view: at most the space under the last message is below the screen.
    private func assertAtTheEnd(_ when: String, line: UInt = #line) {
        XCTAssertLessThanOrEqual(below, FeedMetrics.inset + 1, when, line: line)
    }

    func testOpeningShowsTheNewest() async throws {
        try await open()
        assertAtTheEnd("just opened")
    }

    func testAtTheBottomNewWordsStayInView() async throws {
        try await open()
        let before = feed.contentSize.height
        await sendAndHearALongAnswer()
        XCTAssertGreaterThan(feed.contentSize.height, before + 100, "the answer made it longer")
        assertAtTheEnd("after new words")
    }

    func testScrolledUpDuringAReplyTheConversationStaysPut() async throws {
        try await open()
        await sendAndHearALongAnswer()
        await scroll(to: feed.contentOffset.y - 300)
        let reading = feed.contentOffset.y
        await sayMore()
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
        transport.finish()
        await settle()
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1, "the end of the reply moves nothing either")
    }

    func testBackAtTheBottomNewWordsAreFollowedAgain() async throws {
        try await open()
        await sendAndHearALongAnswer()
        await scroll(to: feed.contentOffset.y - 300)
        await sayMore()
        await scroll(to: feed.contentOffset.y + below)
        await sayMore()
        assertAtTheEnd("followed again")
    }

    func testSendingShowsTheNewestWhereverTheMemberWas() async throws {
        try await open()
        await scroll(to: feed.contentOffset.y - 300)
        model.draft = "Tell me"
        await settle()
        let send = VoiceOverTree.elements(in: window).first { $0.label == "Send" }
        XCTAssertEqual(send?.activate(), true)
        await settle()
        XCTAssertEqual(transport.sent, ["Tell me"])
        assertAtTheEnd("your message is in view")
        transport.start()
        await sayMore()
        assertAtTheEnd("after sending")
    }

    func testAMessageThatFailsLeavesAMemberReadingFurtherUp() async throws {
        try await open()
        await sendAndHearALongAnswer()
        await scroll(to: 200)
        transport.fail("Something went wrong.")
        await settle()
        XCTAssertEqual(model.unsent.count, 1)
        XCTAssertEqual(feed.contentOffset.y, 200, accuracy: 1)
    }

    func testANoteFoundOnComingBackLeavesTheMemberWhereTheyWereReading() async throws {
        try await open()
        await scroll(to: feed.contentOffset.y - 300)
        let reading = feed.contentOffset.y
        model.wentAway()
        transport.conversationIs(old + [ChatMessage(id: "note", author: .marcel, text: "The bins go out tonight.")])
        await model.cameBack()
        await settle()
        XCTAssertEqual(model.messages.last?.id, "note")
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
    }

    func testANoteFoundOnComingBackShowsWhenAtTheBottom() async throws {
        try await open()
        model.wentAway()
        let long = String(repeating: "The bins go out tonight. ", count: 20)
        transport.conversationIs(old + [ChatMessage(id: "note", author: .marcel, text: long)])
        await model.cameBack()
        await settle()
        assertAtTheEnd("the note is in view")
    }

    /// Following as a finger moves the conversation, which a test cannot do to the real screen.
    private let end = Following.Place(top: 1000, below: 0, shown: 600)
    private let up = Following.Place(top: 700, below: 300, shown: 600)

    func testNothingMovesUnderTheFingerAndWhatWasMissedShowsOnLettingGoAtTheBottom() {
        var following = Following()
        XCTAssertFalse(following.scrolling(true))
        XCTAssertFalse(following.shouldShowNews(), "the finger is on it")
        XCTAssertTrue(following.scrolling(false), "let go at the bottom: go to what arrived")
        XCTAssertTrue(following.shouldShowNews())
        XCTAssertFalse(following.scrolling(true))
        XCTAssertFalse(following.scrolling(false), "nothing arrived this time")
    }

    func testLettingGoFurtherUpStaysThere() {
        var following = Following()
        _ = following.scrolling(true)
        following.moved(from: end, to: up)
        XCTAssertFalse(following.shouldShowNews())
        XCTAssertFalse(following.scrolling(false))
        XCTAssertFalse(following.shouldShowNews())
    }

    func testGrowingOrTheKeyboardOpeningIsNotScrollingUp() {
        var following = Following()
        following.moved(from: end, to: Following.Place(top: 1000, below: 300, shown: 600))
        XCTAssertTrue(following.shouldShowNews())
        following.moved(from: end, to: Following.Place(top: 990, below: 300, shown: 600))
        XCTAssertTrue(following.shouldShowNews(), "shifted a little while growing")
        following.moved(from: end, to: Following.Place(top: 900, below: 100, shown: 300))
        XCTAssertTrue(following.shouldShowNews(), "shifted while the keyboard moves")
    }

    func testScrolledUpByFingerWhileTheAnswerGrowsStopsFollowing() {
        var following = Following()
        _ = following.scrolling(true)
        following.moved(from: end, to: Following.Place(top: 950, below: 300, shown: 600))
        _ = following.scrolling(false)
        XCTAssertFalse(following.shouldShowNews())
    }

    func testOnlyTheSpaceUnderTheLastMessageCountsAsTheBottom() {
        var following = Following()
        following.moved(from: end, to: Following.Place(top: 1000 - FeedMetrics.inset, below: FeedMetrics.inset,
                                                       shown: 600))
        XCTAssertTrue(following.shouldShowNews())
        following.moved(from: end, to: Following.Place(top: 998 - FeedMetrics.inset, below: FeedMetrics.inset + 2,
                                                       shown: 600))
        XCTAssertFalse(following.shouldShowNews())
        following.moved(from: up, to: Following.Place(top: 800, below: 200, shown: 600))
        XCTAssertFalse(following.shouldShowNews(), "on the way down, not there yet")
    }

    func testSendingFollowsAgain() {
        var following = Following()
        _ = following.scrolling(true)
        following.moved(from: end, to: up)
        following.sent()
        XCTAssertTrue(following.shouldShowNews())
    }
}
