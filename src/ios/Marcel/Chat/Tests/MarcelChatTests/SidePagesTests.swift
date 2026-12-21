import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// The conversation and the side chats list are two pages (SIDE-1b): the page not shown is out of VoiceOver, and the
/// conversation shown again has every message, also those that came meanwhile, and keeps its place.
@MainActor
final class SidePagesTests: XCTestCase {
    /// A side chats backend with no chats: the list is only needed to be shown.
    final class NoSideChats: SideChatsClient, @unchecked Sendable {
        func list() async throws -> [SideChat] { [] }
        func start() async throws -> SideChat { SideChat(id: "new", title: nil) }
        func delete(_ id: String) async throws {}
        func sendToConversation(_ text: String, from id: String) async throws {}
        func sentToConversation(from id: String) async throws -> [String] { [] }
    }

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

    /// Opens the main conversation with its bar, as when the app starts.
    private func open() async throws {
        transport = HandTransport()
        transport.conversationIs(old)
        model = ChatModel(transport: transport)
        let yours = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        let sides = SideChatsModel(client: NoSideChats()) { _ in
            ChatModel(transport: CannedTransport(thinking: .zero, between: .zero), unsent: MemoryUnsentStore())
        }
        let host = UIHostingController(rootView: ChatScreen(model: model, yours: yours, sides: sides))
        window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 800))
        window.rootViewController = host
        window.makeKeyAndVisible()
        await settle()
        await model.reload()
        await settle()
        feed = try XCTUnwrap(scrollViews(in: host.view).filter { $0 is UICollectionView }
            .max { $0.contentSize.height < $1.contentSize.height })
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
    }

    private func settle() async { try? await Task.sleep(for: .milliseconds(200)) }

    /// Taps a place of the bar by its VoiceOver name.
    private func showPlace(_ name: String) async throws {
        let place = try XCTUnwrap(VoiceOverTree.elements(in: window).first { $0.label == name }, "no \(name) in the bar")
        XCTAssertEqual(place.activate(), true)
        await settle()
        await settle()
    }

    private func labels() -> [String] {
        VoiceOverTree.elements(in: window).map(\.label)
    }

    /// The conversation is out of VoiceOver while the list shows: none of its messages can be read.
    func testTheConversationIsOutOfVoiceOverWhileTheListShows() async throws {
        try await open()
        XCTAssertTrue(labels().contains { $0.hasPrefix("Message 12.") }, "the conversation is read first")

        try await showPlace("Side chats")

        XCTAssertFalse(labels().contains { $0.hasPrefix("Message") }, "a message is still read from the hidden page")
    }

    /// A note that comes while the list shows is there when the conversation shows again.
    func testAMessageThatComesWhileTheListShowsIsThereWhenTheConversationReturns() async throws {
        try await open()
        try await showPlace("Side chats")

        transport.conversationIs(old + [ChatMessage(id: "note", author: .marcel, text: "The bins go out tonight.")])
        await model.reload()
        await settle()
        try await showPlace("Conversation")

        XCTAssertTrue(labels().contains { $0.hasPrefix("The bins go out tonight.") }, "the note is not read by VoiceOver")
    }

    /// The list starts under the avatar, not behind it: its first button is below the avatar's button, so a tap there
    /// reaches the list and not the avatar's sheet (SIDE-1b).
    func testTheListStartsBelowTheAvatar() async throws {
        try await open()
        try await showPlace("Side chats")

        let avatar = try XCTUnwrap(VoiceOverTree.elements(in: window).first { $0.label == "Marcel" || $0.label.hasPrefix("Marcel,") }).object.accessibilityFrame
        let first = try XCTUnwrap(VoiceOverTree.elements(in: window).first { $0.label == "New side chat" }).object.accessibilityFrame
        XCTAssertGreaterThanOrEqual(first.minY, avatar.maxY - 1, "the first button is behind the avatar")
    }

    /// The conversation keeps the place the member left it at, across the list.
    func testTheConversationKeepsItsScrollPlaceAcrossTheList() async throws {
        try await open()
        feed.setContentOffset(CGPoint(x: 0, y: feed.contentOffset.y - 300), animated: false)
        await settle()
        let reading = feed.contentOffset.y

        try await showPlace("Side chats")
        try await showPlace("Conversation")

        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
    }
}
