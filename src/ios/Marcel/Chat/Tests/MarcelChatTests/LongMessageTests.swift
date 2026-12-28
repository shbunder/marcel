import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// The member's own long message at every text size (MAR-180, was MAR-138): on the smallest iPhone, whole and inside the
/// margins, with the conversation at its end so the message's last words are in view. Also when the text size changes
/// while the conversation is open, which is how the member usually meets it.
@MainActor
final class LongMessageTests: XCTestCase {
    /// The smallest iPhone the app runs on (iOS 18): the iPhone SE, 375 by 667 points.
    static let smallest = CGSize(width: 375, height: 667)

    private let long = "Can you remind me tomorrow morning to take the bins out and to call grandma about the weekend plans?"

    private var transport: HandTransport!
    private var model: ChatModel!
    private var host: UIHostingController<ChatScreen>!
    private var window: UIWindow?

    override func tearDown() async throws {
        window?.isHidden = true
        window = nil
    }

    /// Opens the conversation at this text size, as the app does on start.
    private func open(_ messages: [ChatMessage], size: DynamicTypeSize) async {
        window?.isHidden = true
        transport = HandTransport()
        transport.conversationIs(messages)
        model = ChatModel(transport: transport)
        let yours = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        host = UIHostingController(rootView: ChatScreen(model: model, yours: yours))
        host.traitOverrides.preferredContentSizeCategory = UIContentSizeCategory(size)
        let window = UIWindow(frame: CGRect(origin: .zero, size: Self.smallest))
        window.rootViewController = host
        window.makeKeyAndVisible()
        self.window = window
        await settle()
        await model.reload()
        await settle()
    }

    /// The member changes the text size in Settings while the conversation is open.
    private func change(to size: DynamicTypeSize) async {
        host.traitOverrides.preferredContentSizeCategory = UIContentSizeCategory(size)
        await settle()
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
    }

    private var feed: UIScrollView? {
        window.flatMap { scrollViews(in: $0).first { $0 is UICollectionView } }
    }

    /// Where the list stands and how long it is, to see it come to rest.
    private var place: [CGFloat] {
        guard let feed else { return [] }
        return [feed.contentOffset.y, feed.contentSize.height, feed.adjustedContentInset.top,
                feed.adjustedContentInset.bottom]
    }

    /// The same place for four looks in a row, 50 ms apart; up to 10 seconds.
    private func settle() async {
        let start = ContinuousClock.now
        var last = place
        var still = 0
        while still < 4, start.duration(to: .now) < .seconds(10) {
            try? await Task.sleep(for: .milliseconds(50))
            let now = place
            still = now == last ? still + 1 : 0
            last = now
        }
    }

    /// The member's message as it stands on screen, and the height it needs at this size between the margins.
    private func bubble(_ text: String, _ size: DynamicTypeSize) throws -> (frame: CGRect, needs: CGFloat) {
        let found = VoiceOverTree.elements(in: try XCTUnwrap(window))
        let shown = try XCTUnwrap(found.first { $0.label == "You said: \(text)" }, "\(size): the message is not there")
        let needs = UIHostingController(rootView: UserBubble(text: text, look: .standIn).dynamicTypeSize(size))
            .sizeThatFits(in: CGSize(width: Self.smallest.width - 2 * FeedMetrics.inset, height: 100_000)).height
        return (shown.object.accessibilityFrame, needs)
    }

    /// The message is whole and inside the margins, and, as the newest message, its end is in view above the composer.
    private func assertWholeAndInView(_ text: String, _ size: DynamicTypeSize, _ when: String, line: UInt = #line) throws {
        let (frame, needs) = try bubble(text, size)
        let feed = try XCTUnwrap(feed)
        let margin = FeedMetrics.inset
        XCTAssertGreaterThanOrEqual(frame.minX, margin - 0.5, "\(when), \(size): past the left margin", line: line)
        XCTAssertLessThanOrEqual(frame.maxX, Self.smallest.width - margin + 0.5,
                                 "\(when), \(size): past the right margin", line: line)
        XCTAssertEqual(frame.height, needs, accuracy: 1, "\(when), \(size): the message is cut", line: line)
        let bottom = feed.convert(feed.bounds, to: nil).maxY - feed.adjustedContentInset.bottom
        XCTAssertLessThanOrEqual(frame.maxY, bottom + 1, "\(when), \(size): its end is below the screen", line: line)
        XCTAssertGreaterThan(frame.maxY, feed.adjustedContentInset.top, "\(when), \(size): not in view", line: line)
    }

    func testTheMembersLongMessageIsWholeInsideTheMarginsAndInViewAtEverySize() async throws {
        for size in DynamicTypeSize.allCases {
            await open([ChatMessage(id: "m1", author: .member, text: long)], size: size)
            try assertWholeAndInView(long, size, "opened")
        }
    }

    func testItStaysWholeAndInViewWhenTheTextSizeChangesWhileTheConversationIsOpen() async throws {
        await open([ChatMessage(id: "m1", author: .member, text: long)], size: .large)
        for size in DynamicTypeSize.allCases + DynamicTypeSize.allCases.reversed() {
            await change(to: size)
            try assertWholeAndInView(long, size, "changed while open")
        }
    }

    func testAfterAnEarlierConversationTooItStaysInViewWhenTheSizeChanges() async throws {
        let earlier = [
            ChatMessage(id: "e1", author: .member, text: "What is the weather like in Ghent?"),
            ChatMessage(id: "e2", author: .marcel, text: "Sunny and 12 degrees in Ghent this afternoon."),
            ChatMessage(id: "m1", author: .member, text: long),
        ]
        await open(earlier, size: .large)
        for size in DynamicTypeSize.allCases + DynamicTypeSize.allCases.reversed() {
            await change(to: size)
            try assertWholeAndInView(long, size, "changed while open")
        }
    }

    func testSentAtTheLargestSizeItsEndComesIntoView() async throws {
        for size in DynamicTypeSize.allCases where size >= .accessibility3 {
            await open([ChatMessage(id: "e1", author: .member, text: "What is the weather like in Ghent?"),
                        ChatMessage(id: "e2", author: .marcel, text: "Sunny and 12 degrees in Ghent this afternoon.")],
                       size: size)
            model.draft = long
            model.send()
            await settle()
            try assertWholeAndInView(long, size, "sent")
        }
    }

    // MARK: Following, as the text size changes

    private let end = Following.Place(top: 1000, below: 0, shown: 600)
    /// Where the list jumps to while its rows take their new heights: its top, the conversation as long as before.
    private let top = Following.Place(top: -162, below: 1162, shown: 600)

    private var atTheEnd: Following {
        var following = Following()
        following.moved(from: Following.Place(top: 0, below: 1000, shown: 600), to: end)
        return following
    }

    func testAtTheEndAJumpToTheTopAfterTheTextSizeChangedIsNotTheMemberScrolling() {
        var following = atTheEnd
        following.moved(from: end, to: top)
        XCTAssertFalse(following.isFollowingNow, "without a size change, a jump up stops following")

        following = atTheEnd
        following.textSizeChanged()
        following.moved(from: end, to: top)
        XCTAssertTrue(following.isFollowingNow, "the size changed: still at the end")
        following.moved(from: top, to: end)
        following.moved(from: end, to: top)
        XCTAssertTrue(following.isFollowingNow, "every pass of the new heights")
    }

    func testAfterTheTextSizeChangedTheMembersOwnScrollUpStillStopsFollowing() {
        var following = atTheEnd
        following.textSizeChanged()
        _ = following.scrolling(true)
        following.moved(from: end, to: Following.Place(top: 700, below: 300, shown: 600))
        _ = following.scrolling(false)
        XCTAssertFalse(following.isFollowingNow)
        following.moved(from: Following.Place(top: 700, below: 300, shown: 600), to: top)
        XCTAssertFalse(following.isFollowingNow)
    }

    func testAMemberReadingFurtherUpStaysThereWhenTheTextSizeChanges() {
        var following = atTheEnd
        _ = following.scrolling(true)
        following.moved(from: end, to: Following.Place(top: 700, below: 300, shown: 600))
        _ = following.scrolling(false)
        following.textSizeChanged()
        following.moved(from: Following.Place(top: 700, below: 300, shown: 600), to: top)
        XCTAssertFalse(following.isFollowingNow)
        XCTAssertFalse(following.shouldShowNews())
    }
}
