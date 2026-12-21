import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// Conversations with long answers keep scrolling (MAR-115): the real screen in a real window, with accessibility on as
/// for VoiceOver or `hands.py`. Without it the old list did not freeze. A freeze never lets go of the main thread, so
/// `FreezeGuard` ends the run.
@MainActor
final class ChatFreezeTests: XCTestCase {
    private var transport: HandTransport!
    private var model: ChatModel!
    private var window: UIWindow!
    private var feed: UIScrollView!
    private var freezeGuard: FreezeGuard!

    override func setUp() async throws {
        freezeGuard = FreezeGuard(name)
        _ = VoiceOverTree.elements(in: UIView())  // switches accessibility on
    }

    override func tearDown() async throws {
        window?.isHidden = true
        window = nil
        freezeGuard.stop()
    }

    private static let longAnswer = (1...15).map {
        "Paragraph \($0) of the answer, with enough words in it to fill two lines on the screen."
    }.joined(separator: "\n\n")

    /// A long answer with headings, lists and a table: each gives VoiceOver several elements where a paragraph gives one
    /// (MAR-104), so the freeze tests need one too.
    private static let markedAnswer = (1...5).map { n in
        """
        ## Part \(n)

        - first point of part \(n)
        - second point of part \(n)

        | Who | How many |
        |---|---|
        | Nora | \(n) |
        | Grandpa Jos | 2 |

        Paragraph \(n) of the answer, with enough words in it to fill two lines on the screen.
        """
    }.joined(separator: "\n\n")

    /// Questions that each got a long answer, and a last one that got a short one.
    private func conversation(longAnswers: Int, answer: String = longAnswer) -> [ChatMessage] {
        (1...longAnswers).flatMap {
            [ChatMessage(id: "q\($0)", author: .member, text: "Question \($0)", time: .now),
             ChatMessage(id: "a\($0)", author: .marcel, text: answer, time: .now)]
        } + [ChatMessage(id: "last-q", author: .member, text: "Thanks"),
             ChatMessage(id: "last-a", author: .marcel, text: "You are welcome.")]
    }

    private func open(_ messages: [ChatMessage], text size: UIContentSizeCategory = .large) async throws {
        transport = HandTransport()
        transport.conversationIs(messages)
        model = ChatModel(transport: transport)
        let yours = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        let host = UIHostingController(rootView: ChatScreen(model: model, yours: yours))
        window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.traitOverrides.preferredContentSizeCategory = size
        window.rootViewController = host
        // What the status bar and the home indicator take on an iPhone.
        host.additionalSafeAreaInsets = UIEdgeInsets(top: 62, left: 0, bottom: 34, right: 0)
        window.makeKeyAndVisible()
        await settle()
        await model.reload()
        await settle()
        _ = VoiceOverTree.elements(in: window)
        await settle()
        // The conversation's list, not a scroll view of the page container around it (SIDE-1b): the list is the one
        // collection view on the screen.
        feed = try XCTUnwrap(scrollViews(in: host.view).filter { $0 is UICollectionView }
            .max { $0.contentSize.height < $1.contentSize.height })
        XCTAssertGreaterThan(feed.contentSize.height, 1000, "the conversation is longer than the screen")
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
    }

    private func settle() async { try? await Task.sleep(for: .milliseconds(150)) }

    private var top: CGFloat { -feed.adjustedContentInset.top }
    private var bottom: CGFloat { feed.contentSize.height + feed.adjustedContentInset.bottom - feed.bounds.height }

    /// Moves the conversation as a finger does: a little every frame, never past its ends.
    private func swipe(by distance: CGFloat, perFrame step: CGFloat = 60) async {
        var left = abs(distance)
        while left > 0 {
            let y = feed.contentOffset.y + (distance < 0 ? -1 : 1) * min(step, left)
            feed.setContentOffset(CGPoint(x: 0, y: min(max(y, top), bottom)), animated: false)
            left -= step
            try? await Task.sleep(for: .milliseconds(16))
        }
    }

    private func swipe(toTheTop up: Bool) async {
        for _ in 1...600 where up ? feed.contentOffset.y > top + 1 : feed.contentOffset.y < bottom - 1 {
            await swipe(by: up ? -200 : 200, perFrame: 200)
        }
        XCTAssertEqual(feed.contentOffset.y, up ? top : bottom, accuracy: 60, "reached the end")
    }

    private func upAndBack(_ size: UIContentSizeCategory, keyboard: CGFloat = 0) async throws {
        try await open(conversation(longAnswers: 6), text: size)
        for distance in [1200, 400, 2000] as [CGFloat] {
            // The room the keyboard takes, without the keyboard itself, which the test runner cannot show. Swiping down
            // pushes it away.
            let insets = try XCTUnwrap(window.rootViewController?.additionalSafeAreaInsets)
            window.rootViewController?.additionalSafeAreaInsets.bottom += keyboard
            await settle()
            await swipe(by: -distance / 2)
            window.rootViewController?.additionalSafeAreaInsets = insets
            await swipe(by: -distance / 2)
            await settle()
            XCTAssertLessThan(feed.contentOffset.y, bottom - 100, "it went up")
            await swipe(by: 2500, perFrame: 150)
            await settle()
        }
    }

    func testUpAndBackDown() async throws { try await upAndBack(.large) }

    func testUpAndBackDownAtTheLargestText() async throws {
        try await upAndBack(.accessibilityExtraExtraExtraLarge)
    }

    func testUpAndBackDownWithTheKeyboardUp() async throws { try await upAndBack(.large, keyboard: 302) }

    func testUpAndBackDownWithTheKeyboardUpAtTheLargestText() async throws {
        try await upAndBack(.accessibilityExtraExtraExtraLarge, keyboard: 302)
    }

    /// Long answers with headings, lists and tables keep scrolling up and back at the largest text (MAR-104 gives
    /// each row, item and heading its own element, so the screen holds many more elements than before).
    func testLongAnswersWithHeadingsListsAndTablesKeepScrollingAtTheLargestText() async throws {
        try await open(conversation(longAnswers: 6, answer: Self.markedAnswer), text: .accessibilityExtraExtraExtraLarge)
        for distance in [1200, 2000] as [CGFloat] {
            await swipe(by: -distance / 2)
            await swipe(by: -distance / 2)
            await settle()
            XCTAssertLessThan(feed.contentOffset.y, bottom - 100, "it went up")
            await swipe(by: 2500, perFrame: 150)
            await settle()
        }
    }

    func testOpeningAtTheLargestText() async throws {
        try await open([ChatMessage(id: "q", author: .member, text: "Tell me"),
                        ChatMessage(id: "a", author: .marcel, text: Self.longAnswer),
                        ChatMessage(id: "n1", author: .marcel, text: "The bins go out tonight."),
                        ChatMessage(id: "n2", author: .marcel, text: "The bins go out tomorrow.")],
                       text: .accessibilityExtraExtraExtraLarge)
        await settle()
    }

    func testFromEndToEndAndBackSeveralTimes() async throws {
        try await open(conversation(longAnswers: 10))
        for _ in 1...3 {
            await swipe(toTheTop: true)
            await swipe(toTheTop: false)
        }
    }

    func testFromEndToEndAndBackWhileAnAnswerArrives() async throws {
        try await open(conversation(longAnswers: 10))
        model.draft = "Tell me"
        model.send()
        transport.start()
        let words = Task {
            while !Task.isCancelled {
                transport.say("New words of the answer. ")
                try? await Task.sleep(for: .milliseconds(100))
            }
        }
        for _ in 1...3 {
            await swipe(toTheTop: true)
            await swipe(toTheTop: false)
        }
        words.cancel()
        XCTAssertGreaterThan(try XCTUnwrap(model.messages.last).text.count, 300, "words arrived meanwhile")
    }

    func testHundredsOfMessagesOpenAtTheNewestAndScroll() async throws {
        try await open(conversation(longAnswers: 150))
        XCTAssertEqual(feed.contentOffset.y, bottom, accuracy: FeedMetrics.inset + 1)
        await swipe(by: -20_000, perFrame: 200)
        XCTAssertLessThan(feed.contentOffset.y, bottom - 10_000, "it went up")
        await swipe(toTheTop: false)
    }
}
