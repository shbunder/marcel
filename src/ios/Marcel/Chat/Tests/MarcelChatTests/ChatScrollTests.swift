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
    private func open(_ messages: [ChatMessage]? = nil, isLong: Bool = true, older: String? = nil,
                      live: Bool = false) async throws {
        window?.isHidden = true
        transport = HandTransport()
        transport.isLive = live
        transport.conversationIs(messages ?? old, older: older)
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
        if isLong {
            XCTAssertGreaterThan(feed.contentSize.height, 1000, "the conversation is longer than the screen")
        }
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
    }

    /// What the tests read: where each list on screen stands and how long it is, and what the model holds.
    private struct Look: Equatable {
        var lists: [[CGFloat]]
        var messages: [String]
        var arriving: [Bool]
        var unsent: Int
        var status: ChatModel.Status?
    }

    private var look: Look {
        Look(lists: (window.map(scrollViews) ?? []).map {
                 [$0.contentOffset.y, $0.contentSize.height, $0.bounds.height, $0.adjustedContentInset.top,
                  $0.adjustedContentInset.bottom]
             },
             messages: model?.messages.map(\.text) ?? [], arriving: model?.messages.map(\.isArriving) ?? [],
             unsent: model?.unsent.count ?? 0, status: model?.status)
    }

    /// Lets the screen come to rest (MAR-225): what the model holds, and where the list stands and how long it is, the
    /// same for four looks in a row, 50 ms apart, so at least 200 ms. A fixed time was not enough on a busy Mac: the
    /// replies and the list's layout took longer to come in than the time waited. Up to 10 seconds; a list that never
    /// comes to rest goes on to the check, which says what is wrong.
    private func settle() async {
        let start = ContinuousClock.now
        var last = look
        var still = 0
        while still < 4, start.duration(to: .now) < .seconds(10) {
            try? await Task.sleep(for: .milliseconds(50))
            let now = look
            still = now == last ? still + 1 : 0
            last = now
        }
    }

    /// Waits until the model is in the state the test goes on from, up to 10 seconds, then lets the screen rest.
    /// Should it never get there, the check that follows fails.
    private func until(_ state: () -> Bool) async {
        let start = ContinuousClock.now
        while !state(), start.duration(to: .now) < .seconds(10) { try? await Task.sleep(for: .milliseconds(20)) }
        await settle()
    }

    /// The reply failed: wait for the model to keep the message.
    private func failed(_ text: String) async {
        transport.fail(text)
        await until { model.unsent.count == 1 }
    }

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
        XCTAssertGreaterThanOrEqual(below, -1, "\(when): not past the end", line: line)
    }

    /// Like `assertAtTheEnd`, but first lets the list come to rest. A reload that changes the length of the conversation
    /// moves the end for a moment (MAR-131: up to about 0.3 s), so the place is read once it has settled, for 20 rests.
    /// The limit is the same, and a place that never settles still fails.
    private func settledAtTheEnd(_ when: String, line: UInt = #line) async {
        for _ in 1...20 where !(below <= FeedMetrics.inset + 1 && below >= -1) { await settle() }
        assertAtTheEnd(when, line: line)
    }

    func testOpeningShowsTheNewest() async throws {
        try await open()
        assertAtTheEnd("just opened")
    }

    /// How low on the screen a message ends. What just arrived may take a moment to be in the tree. A reply is read a
    /// paragraph at a time (MAR-104), so the text is looked for last: the newest paragraph is at the foot of the answer.
    private func end(of message: String) async throws -> CGFloat {
        for _ in 1...10 {
            let found = VoiceOverTree.elements(in: window).last { $0.label.contains(message) }
            await settle()
            if let found { return found.object.accessibilityFrame.maxY }
        }
        throw XCTestError(.failureWhileWaiting, userInfo: [NSLocalizedDescriptionKey: "not on screen: \(message)"])
    }

    func testAConversationShorterThanTheScreenStandsAtTheBottomToo() async throws {
        let last = ChatMessage(id: "last", author: .marcel, text: "You are welcome.")
        try await open(old + [last])
        // All of it fits, with the space under the last message.
        let low = try await end(of: last.text) - FeedMetrics.inset
        try await open([ChatMessage(id: "hi", author: .member, text: "Hi"), last], isLong: false)
        var place = try await end(of: last.text)
        XCTAssertEqual(place, low, accuracy: 1)
        model.draft = "Tell me"
        model.send()
        await settle()
        transport.start()
        for count in 1...8 {
            transport.say("Some words.\n\n")
            await settle()
            place = try await end(of: "Some words.")
            XCTAssertEqual(place, low, accuracy: 2, "with \(count) lines of the answer")
        }
        transport.finish()
        await settle()
        place = try await end(of: "Some words.")
        XCTAssertEqual(place, low, accuracy: 2, "at the end of the answer")
        model.draft = "Tell me more"
        model.send()
        await settle()
        transport.start()
        for _ in 1...4 { await sayMore() }
        XCTAssertGreaterThan(feed.contentSize.height, 1000, "longer than the screen by now")
        assertAtTheEnd("grown past the screen")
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

    /// The whole answer then comes in below the screen.
    /// MAR-107: scrolling to the very top asks for the messages before the newest page. What the member reads stays
    /// where it was, and nothing shows twice.
    func testScrollingToTheTopLoadsTheOlderMessagesAndTheReaderStaysPut() async throws {
        let earlier = (1...12).map {
            ChatMessage(id: "early\($0)", author: $0.isMultiple(of: 2) ? .marcel : .member,
                        text: "Earlier \($0). " + String(repeating: "Some words to fill the line. ", count: 6))
        }
        try await open(older: "cursor-1")
        transport.earlierPagesAre([(earlier, nil)])
        transport.holdsEarlier = true

        // The top comes into view: the older page is asked for, and held until the test lets it in.
        await scroll(to: -feed.adjustedContentInset.top)
        await until { !transport.earlierCursors.isEmpty }
        XCTAssertEqual(transport.earlierCursors, ["cursor-1"], "asked once, when the top came into view")
        let (offsetBefore, heightBefore) = (feed.contentOffset.y, feed.contentSize.height)

        transport.releaseEarlier()
        await until { model.messages.count == 24 }

        XCTAssertEqual(model.messages.count, 24, "the twelve earlier messages and the twelve shown")
        XCTAssertEqual(Set(model.messages.map(\.id)).count, 24, "nothing shows twice")
        XCTAssertNil(model.olderCursor, "the very first message is shown")
        // The reader was at the top: the messages that came in above it move it down by exactly what they add.
        let added = feed.contentSize.height - heightBefore
        XCTAssertGreaterThan(added, 600, "the twelve earlier messages are long")
        XCTAssertEqual(feed.contentOffset.y, offsetBefore + added, accuracy: 1, "the reader stayed where they were")
    }

    func testScrolledUpBeforeTheFirstWordsTheConversationStaysPut() async throws {
        try await open()
        model.draft = "Tell me"
        model.send()
        await settle()
        transport.start()
        await settle()
        await scroll(to: feed.contentOffset.y - 300)
        let reading = feed.contentOffset.y
        await sayMore()
        transport.finish()
        await settle()
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
        // The list knows how long the answer is once it was on screen: go there.
        for _ in 1...5 { await scroll(to: feed.contentOffset.y + below) }
        XCTAssertGreaterThan(feed.contentOffset.y - reading, 600, "the answer is there, further down")
    }

    /// A question and its answer come in below the screen: asked on another phone, or sent just before leaving the app.
    func testComingBackToAnAnswerBeingWrittenLeavesAReaderInPlace() async throws {
        try await open()
        await scroll(to: feed.contentOffset.y - 300)
        let reading = feed.contentOffset.y
        model.wentAway()
        transport.conversationIs(old + [ChatMessage(id: "asked", author: .member, text: "Tell me")], running: true)
        transport.followingIsByHand = true
        let back = Task { await model.cameBack() }
        await settle()
        await sayMore()
        XCTAssertTrue(model.messages.last?.isArriving == true)
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
        transport.conversationIs(model.messages)
        transport.finish()
        await back.value
        await settle()
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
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
        await failed("Something went wrong.")
        XCTAssertEqual(model.unsent.count, 1)
        XCTAssertEqual(feed.contentOffset.y, 200, accuracy: 1)
    }

    /// A `List` told to go to a row that is just leaving stops the app.
    func testMessagesThatLeaveAtTheBottomKeepTheEndInView() async throws {
        try await open()
        for _ in 1...3 {
            await sendAndHearALongAnswer()
            await failed("Something went wrong.")
            await settledAtTheEnd("the message failed")
            model.dismiss(try XCTUnwrap(model.unsent.last).id)
            await settle()
            await settledAtTheEnd("dismissed")
        }
        for count in [4, 12, 1, 0, 12, 2] {
            transport.conversationIs(Array(old.suffix(count)))
            await model.reload()
            await settle()
            // Older messages already shown stay above the newest ones (MAR-107), so the newest ones are checked, not the count.
            XCTAssertEqual(model.messages.suffix(count).map(\.id), old.suffix(count).map(\.id))
            XCTAssertEqual(model.messages.map(\.id), old.suffix(model.messages.count).map(\.id))
            await settledAtTheEnd("\(count) messages")
        }
    }

    /// MAR-101's review: a failed message dismissed while the member is only a little way up left blank space under the
    /// conversation, because the old height was put back although the conversation had become shorter.
    func testDismissingAFailedMessageWhileScrolledUpALittleKeepsTheEndInView() async throws {
        let texts = ["Short.", String(repeating: "A long message of several lines. ", count: 20)]
        for text in texts {
            for up in [60, 120] as [CGFloat] {
                try await open()
                model.draft = text
                model.send()
                transport.start()
                await sayMore()
                await failed("Something went wrong.")
                XCTAssertEqual(model.unsent.count, 1, "the message failed")
                await scroll(to: feed.contentOffset.y - up)
                model.dismiss(try XCTUnwrap(model.unsent.last).id)
                await settle()
                XCTAssertGreaterThanOrEqual(below, -1,
                    "\(text.count) characters, \(up) points up, dismissed: not past the end")
            }
        }
    }

    /// The same for "Try again": the failed row goes when the message is sent again, so the conversation changes length too.
    func testTryingAgainWhileScrolledUpALittleKeepsTheEndInView() async throws {
        let texts = ["Short.", String(repeating: "A long message of several lines. ", count: 20)]
        for text in texts {
            for up in [60, 120] as [CGFloat] {
                try await open()
                model.draft = text
                model.send()
                transport.start()
                await sayMore()
                await failed("Something went wrong.")
                XCTAssertEqual(model.unsent.count, 1, "the message failed")
                await scroll(to: feed.contentOffset.y - up)
                XCTAssertNotNil(model.tryAgain(try XCTUnwrap(model.unsent.last).id), "the message can be tried again")
                transport.start()
                await sayMore()
                await failed("Something went wrong again.")
                XCTAssertGreaterThanOrEqual(below, -1,
                    "\(text.count) characters, \(up) points up, tried again: not past the end")
            }
        }
    }

    /// A tap on the status bar or VoiceOver moves the conversation without a finger, over rows whose length is a guess.
    func testJumpingUpOverUnseenLongAnswersIsNotUndone() async throws {
        for screens in 1...6 {
            let uneven = (1...16).map { number in
                ChatMessage(id: "m\(number)", author: number.isMultiple(of: 2) ? .marcel : .member,
                            text: String(repeating: "Some words.\n\n", count: 1 + number * number % 23))
            }
            try await open(uneven)
            let start = feed.contentOffset.y
            await scroll(to: start - CGFloat(screens) * 500)
            XCTAssertGreaterThan(below, 300, "\(screens) times 500 points up")
            await sendAndHearALongAnswer()
            XCTAssertGreaterThan(below, 300, "\(screens) times 500 points up, and news")
        }
    }

    func testAnOpenedWorkLineIsStillOpenAfterScrollingAway() async throws {
        let work = Work(steps: ["Looked in the calendar"], started: .now.addingTimeInterval(-6), finished: .now)
        try await open([ChatMessage(id: "w", author: .marcel, text: "Dentist at nine.", work: work)] + old + old.map {
            ChatMessage(id: "more " + $0.id, author: $0.author, text: $0.text)
        })
        for _ in 1...8 { await scroll(to: -feed.adjustedContentInset.top) }
        let line = VoiceOverTree.elements(in: window).first { $0.label.hasPrefix("Worked") }
        XCTAssertEqual(line?.activate(), true)
        _ = try await end(of: "Looked in the calendar")
        for _ in 1...5 { await scroll(to: feed.contentOffset.y + below) }
        for _ in 1...8 { await scroll(to: -feed.adjustedContentInset.top) }
        _ = try await end(of: "Looked in the calendar")
    }

    func testTheConversationDoesNotLookLikeAList() async throws {
        let notes = (1...50).map { ChatMessage(id: "n\($0)", author: .marcel, text: "Note number \($0).") }
        try await open(notes)
        _ = try await end(of: "Note number 50.")
        // The list also keeps rows it is done with, from the top: look at the last fifteen.
        let read = VoiceOverTree.elements(in: window)
        let frames = try (36...50).map { number in
            try XCTUnwrap(read.first { $0.label == "Note number \(number)." }).object.accessibilityFrame
        }
        for (above, under) in zip(frames, frames.dropFirst()) {
            XCTAssertEqual(under.minY - above.maxY, FeedMetrics.spacing, accuracy: 0.7)
            XCTAssertEqual(under.minX, FeedMetrics.inset, accuracy: 0.7)
        }
        // No lines between the messages, and no colour behind them: one colour beside the words.
        XCTAssertGreaterThan(try colours(in: CGRect(x: 14, y: 250, width: 88, height: 400)), 1, "the words are drawn")
        XCTAssertEqual(try colours(in: CGRect(x: 300, y: 250, width: 88, height: 400)), 1)
    }

    private func colours(in place: CGRect) throws -> Int {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 2
        let picture = UIGraphicsImageRenderer(size: place.size, format: format).image { context in
            context.cgContext.translateBy(x: -place.minX, y: -place.minY)
            window.layer.render(in: context.cgContext)
        }
        let image = try XCTUnwrap(picture.cgImage)
        let bytes = try XCTUnwrap(image.dataProvider?.data as Data?)
        var found: Set<Data> = []
        for y in 0..<image.height {
            for x in 0..<image.width {
                let start = y * image.bytesPerRow + x * image.bitsPerPixel / 8
                found.insert(bytes.subdata(in: start..<start + image.bitsPerPixel / 8))
            }
        }
        return found.count
    }

    func testSwipingDownPutsTheKeyboardAway() async throws {
        try await open()
        XCTAssertTrue([.interactive, .interactiveWithAccessory].contains(feed.keyboardDismissMode))
    }

    func testScrolledUpOnlyALittleStaysPutToo() async throws {
        try await open()
        await sendAndHearALongAnswer()
        await scroll(to: feed.contentOffset.y + below - FeedMetrics.inset - 10)
        let reading = feed.contentOffset.y
        await sayMore()
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
    }

    /// The room the keyboard takes, without the keyboard itself, which the test runner cannot show.
    func testTheKeyboardOpeningKeepsTheNewestInViewAndAReaderInPlace() async throws {
        try await open()
        await sendAndHearALongAnswer()
        window.rootViewController?.additionalSafeAreaInsets.bottom = 300
        await settle()
        await sayMore()
        assertAtTheEnd("typing while the answer arrives")
        window.rootViewController?.additionalSafeAreaInsets.bottom = 0
        await settle()
        await scroll(to: 300)
        window.rootViewController?.additionalSafeAreaInsets.bottom = 300
        await settle()
        await sayMore()
        XCTAssertEqual(feed.contentOffset.y, 300, accuracy: 1)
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

    func testWhatIsSaidOnAnotherPhoneLeavesTheMemberWhereTheyWereReading() async throws {
        try await open(live: true)
        await until { transport.liveOpenNow == 1 }
        await scroll(to: feed.contentOffset.y - 300)
        let reading = feed.contentOffset.y
        let long = String(repeating: "Said on the other phone. ", count: 20)
        transport.conversationIs(old + [ChatMessage(id: "other", author: .member, text: long),
                                        ChatMessage(id: "other.0", author: .marcel, text: long)])

        transport.changed(7)

        await until { model.messages.last?.id == "other.0" }
        XCTAssertEqual(model.messages.last?.id, "other.0")
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
        model.wentAway()
    }

    func testWhatIsSaidOnAnotherPhoneShowsWhenAtTheBottom() async throws {
        try await open(live: true)
        await until { transport.liveOpenNow == 1 }
        let long = String(repeating: "Said on the other phone. ", count: 20)
        transport.conversationIs(old + [ChatMessage(id: "other", author: .member, text: long)])

        transport.changed(7)

        await until { model.messages.last?.id == "other" }
        XCTAssertEqual(model.messages.last?.id, "other")
        await settledAtTheEnd("what the other phone said is in view")
        model.wentAway()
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

    /// Each new empty space lays the list out again, so one that keeps changing freezes the app.
    func testTheEmptySpaceComesToRest() {
        XCTAssertEqual(Room(shown: 300, left: 120).emptySpace(now: 0), 120, "a short conversation")
        XCTAssertEqual(Room(shown: 300, left: -40).emptySpace(now: 120), 80, "it grew")
        XCTAssertEqual(Room(shown: 300, left: -500).emptySpace(now: 80), 0, "longer than the screen")
        XCTAssertEqual(Room(shown: 300, left: 300).emptySpace(now: 300), 300, "never more than the screen")
        let now: CGFloat = 81.0 + 2.0 / 3
        for rounding: CGFloat in [now.ulp, -now.ulp, 1.0 / 3, -1.0 / 3] {
            XCTAssertEqual(Room(shown: 301, left: rounding).emptySpace(now: now), now, "rounding is no change")
        }
    }

    /// Following as a finger moves the conversation, which a test cannot do to the real screen.
    private let end = Following.Place(top: 1000, below: 0, shown: 600)
    private var atTheEnd: Following {
        var following = Following()
        following.moved(from: Following.Place(top: 0, below: 1000, shown: 600), to: end)
        return following
    }
    private let up = Following.Place(top: 700, below: 300, shown: 600)

    /// iOS 27 can leave a list below its own end when its rows turn out shorter than it thought (MAR-211).
    func testAGapUnderTheConversationIsPastTheEndAndTheSpaceUnderTheLastMessageIsNot() {
        for below in [FeedMetrics.inset, 0, -1] {
            XCTAssertFalse(Following.Place(top: 1000, below: below, shown: 600).isPastTheEnd, "\(below) below")
        }
        XCTAssertTrue(Following.Place(top: 1000, below: -1.5, shown: 600).isPastTheEnd)
    }

    func testNothingMovesUnderTheFingerAndWhatWasMissedShowsOnLettingGoAtTheBottom() {
        var following = atTheEnd
        XCTAssertFalse(following.scrolling(true))
        XCTAssertFalse(following.shouldShowNews(), "the finger is on it")
        XCTAssertTrue(following.scrolling(false), "let go at the bottom: go to what arrived")
        XCTAssertTrue(following.shouldShowNews())
        XCTAssertFalse(following.scrolling(true))
        XCTAssertFalse(following.scrolling(false), "nothing arrived this time")
    }

    func testJumpingUpWhileTheListLearnsItsLengthIsScrollingUp() {
        var following = atTheEnd
        following.moved(from: end, to: Following.Place(top: 500, below: 800, shown: 600))
        XCTAssertFalse(following.isFollowingNow)
        XCTAssertFalse(following.shouldShowNews())
    }

    func testOnlyLookingWhetherItFollowsIsNoNews() {
        var following = atTheEnd
        _ = following.scrolling(true)
        XCTAssertFalse(following.isFollowingNow, "the finger is on it")
        XCTAssertFalse(following.scrolling(false), "nothing arrived")
        XCTAssertTrue(following.isFollowingNow)
    }

    func testLettingGoFurtherUpStaysThere() {
        var following = atTheEnd
        _ = following.scrolling(true)
        following.moved(from: end, to: up)
        XCTAssertFalse(following.shouldShowNews())
        XCTAssertFalse(following.scrolling(false))
        XCTAssertFalse(following.shouldShowNews())
    }

    func testGrowingOrTheKeyboardOpeningIsNotScrollingUp() {
        var following = atTheEnd
        following.moved(from: end, to: Following.Place(top: 1000, below: 300, shown: 600))
        XCTAssertTrue(following.shouldShowNews())
        following.moved(from: end, to: Following.Place(top: 990, below: 300, shown: 600))
        XCTAssertTrue(following.shouldShowNews(), "shifted a little while growing")
        following.moved(from: end, to: Following.Place(top: 900, below: 100, shown: 300))
        XCTAssertTrue(following.shouldShowNews(), "shifted while the keyboard moves")
    }

    func testScrolledUpByFingerWhileTheAnswerGrowsStopsFollowing() {
        var following = atTheEnd
        _ = following.scrolling(true)
        following.moved(from: end, to: Following.Place(top: 950, below: 300, shown: 600))
        _ = following.scrolling(false)
        XCTAssertFalse(following.shouldShowNews())
    }

    func testAFingerRestingAtTheBottomKeepsFollowing() {
        var following = atTheEnd
        following.moved(from: up, to: end)
        _ = following.scrolling(true)
        following.moved(from: end, to: Following.Place(top: 1000, below: 300, shown: 600))
        XCTAssertFalse(following.shouldShowNews())
        XCTAssertTrue(following.scrolling(false), "let go: go to what arrived")
    }

    func testBouncingBackFromPastTheBottomIsNotScrollingUp() {
        var following = atTheEnd
        _ = following.scrolling(true)
        following.moved(from: end, to: Following.Place(top: 1050, below: -50, shown: 600))
        // A line arrives, and the bounce goes on to where the end was.
        following.moved(from: Following.Place(top: 1050, below: -50, shown: 600),
                        to: Following.Place(top: 1030, below: 30, shown: 600))
        following.moved(from: Following.Place(top: 1030, below: 30, shown: 600),
                        to: Following.Place(top: 1000, below: 60, shown: 600))
        XCTAssertFalse(following.shouldShowNews())
        XCTAssertTrue(following.scrolling(false))
    }

    func testOnlyTheMembersFingerCountsAsScrolling() {
        for phase in [ScrollPhase.tracking, .interacting, .decelerating] {
            XCTAssertTrue(Following.isByTheMember(phase), "\(phase)")
        }
        XCTAssertFalse(Following.isByTheMember(.idle))
        XCTAssertFalse(Following.isByTheMember(.animating))
    }

    func testOnlyTheSpaceUnderTheLastMessageCountsAsTheBottom() {
        var following = atTheEnd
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
        var following = atTheEnd
        _ = following.scrolling(true)
        following.moved(from: end, to: up)
        following.sent()
        XCTAssertTrue(following.shouldShowNews())
    }
}
