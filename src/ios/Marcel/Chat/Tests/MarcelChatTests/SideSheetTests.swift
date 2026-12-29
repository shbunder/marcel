import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// The side chats come as a sheet over the conversation (SIDE-1b, ADR-025): the conversation stays on screen under it,
/// where it was, and has every message when the sheet goes, also those that came meanwhile. The avatar stays in view.
@MainActor
final class SideSheetTests: XCTestCase {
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
        window?.rootViewController?.dismiss(animated: false)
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
        feed = try XCTUnwrap(scrollViews(in: host.view).max { $0.contentSize.height < $1.contentSize.height })
    }

    private func scrollViews(in view: UIView) -> [UIScrollView] {
        ((view as? UIScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
    }

    private func settle() async { try? await Task.sleep(for: .milliseconds(300)) }

    /// Taps a button by its VoiceOver name, wherever it is on screen, and waits for the sheet to move.
    private func tap(_ name: String) async throws {
        let button = try XCTUnwrap(element(name), "no \(name) on screen: \(labels())")
        XCTAssertEqual(button.activate(), true)
        for _ in 0..<5 { await settle() }
    }

    private func element(_ name: String) -> VoiceOverTree.Element? {
        VoiceOverTree.elements(in: window).first { $0.label == name }
    }

    private func labels() -> [String] {
        VoiceOverTree.elements(in: window).map(\.label)
    }

    // The test runner has no window scene, so a sheet is asked for but never drawn: what is in it, and where it stands
    // on a phone, the side-chats journeys check (scripts/journeys.py).

    func testTheBarOpensASheetOverTheConversationWhichStaysOnScreenWhereItWas() async throws {
        try await open()
        feed.setContentOffset(CGPoint(x: 0, y: feed.contentOffset.y - 300), animated: false)
        await settle()
        let reading = feed.contentOffset.y

        try await tap("Side chats")

        XCTAssertNotNil(window.rootViewController?.presentedViewController, "the list is not a sheet over the conversation")
        XCTAssertNotNil(feed.window, "the conversation left the screen")
        XCTAssertFalse(feed.isHidden)
        XCTAssertEqual(feed.alpha, 1)
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1)
        XCTAssertEqual(element("Side chats")?.isSelected, true, "the bar does not show the side chats as the place")
    }

    func testAMessageThatComesWhileTheSheetIsUpIsReadWhenItGoes() async throws {
        try await open()
        try await tap("Side chats")

        transport.conversationIs(old + [ChatMessage(id: "note", author: .marcel, text: "The bins go out tonight.")])
        await model.reload()
        await settle()
        // Gone from UIKit, as a drag down takes it away; the sheet's own button closes it the same way on a phone.
        window.rootViewController?.presentedViewController?.dismiss(animated: false)
        for _ in 0..<3 { await settle() }

        XCTAssertTrue(labels().contains { $0.hasPrefix("The bins go out tonight.") }, "the note is not read by VoiceOver")
    }

    /// The sheet reaches up to just under the avatar, and never lower than half the screen (a very tall avatar line at
    /// the largest text size).
    func testTheSheetStandsUnderTheAvatar() {
        XCTAssertEqual(SideChatsSheet.height(screen: 852, avatarEnd: 160), 692)
        XCTAssertEqual(SideChatsSheet.height(screen: 852, avatarEnd: 600), 426)
    }

    /// Opening a side chat from the list shows it, with its own way back, and the screen keeps answering: in a
    /// navigation stack inside the sheet, iOS laid the side chat out for ever and the app hung (SIDE-1b).
    func testANewSideChatOpensOverTheListWithoutTheScreenFreezing() async throws {
        let freezeGuard = FreezeGuard(name)
        defer { freezeGuard.stop() }
        let sides = SideChatsModel(client: NoSideChats()) { _ in
            ChatModel(transport: CannedTransport(thinking: .zero, between: .zero), unsent: MemoryUnsentStore())
        }
        window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 700))
        window.rootViewController = UIHostingController(rootView: SheetHost(sides: sides))
        window.makeKeyAndVisible()
        await settle()

        try await tap("New side chat")

        XCTAssertNotNil(element("Back to side chats"), "the side chat did not open: \(labels())")
        XCTAssertNotNil(element("Delete side chat"))
        try await tap("Back to side chats")
        XCTAssertNotNil(element("New side chat"), "not back on the list: \(labels())")
    }
}

extension SideSheetTests {
    /// The header of the list and of a side chat: what stands at the left and what stands at the right are as far from
    /// their edge, inside the sheet's rounded corners, and on one line (the owner, question 62).
    private func assertHeaderFitsTheCorners(left: String, right: String, file: StaticString = #filePath,
                                            line: UInt = #line) throws {
        let elements = VoiceOverTree.elements(in: window)
        let leading = try XCTUnwrap(elements.first { $0.label == left }, "\(elements)").object.accessibilityFrame
        let trailing = try XCTUnwrap(elements.first { $0.label == right }, "\(elements)").object.accessibilityFrame
        let width = window.bounds.width
        XCTAssertEqual(leading.minX, width - trailing.maxX, accuracy: 0.5, "not as far from both edges", file: file, line: line)
        XCTAssertGreaterThanOrEqual(leading.minX, SheetHeader.inset - 0.5, "inside the rounded corner", file: file, line: line)
        XCTAssertGreaterThanOrEqual(leading.minY, SheetHeader.top - 0.5, "under the rounded corner", file: file, line: line)
        XCTAssertEqual(leading.midY, trailing.midY, accuracy: 0.5, "not on one line", file: file, line: line)
    }

    private func showSheet(_ open: SideChat? = nil, size: DynamicTypeSize = .large) async {
        let sides = SideChatsModel(client: NoSideChats()) { _ in
            ChatModel(transport: CannedTransport(thinking: .zero, between: .zero), unsent: MemoryUnsentStore())
        }
        window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 700))
        window.rootViewController = UIHostingController(
            rootView: SheetHost(sides: sides, start: open.map { [$0] } ?? []).dynamicTypeSize(size))
        window.makeKeyAndVisible()
        await settle()
    }

    func testTheListsTitleAndCloseStandAlikeInTheCorners() async throws {
        for size in [DynamicTypeSize.large, .accessibility5] {
            await showSheet(size: size)
            try assertHeaderFitsTheCorners(left: "Side chats", right: "Back to the conversation")
        }
    }

    func testASideChatsBackAndBinStandAlikeInTheCorners() async throws {
        for size in [DynamicTypeSize.large, .accessibility5] {
            await showSheet(SideChat(id: "a", title: "Plan the week"), size: size)
            try assertHeaderFitsTheCorners(left: "Back to side chats", right: "Delete side chat")
        }
    }
}

/// The side chats sheet's content with a place of its own, as the sheet holds it.
private struct SheetHost: View {
    var sides: SideChatsModel
    @State private var path: [SideChat]

    init(sides: SideChatsModel, start: [SideChat] = []) {
        self.sides = sides
        _path = State(initialValue: start)
    }

    var body: some View {
        SideChatsSheet(sides: sides, path: $path) {}
    }
}
