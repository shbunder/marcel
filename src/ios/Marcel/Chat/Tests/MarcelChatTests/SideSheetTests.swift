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
        let shown = SheetPath()
        window.rootViewController = UIHostingController(rootView: SheetHost(sides: sides, shown: shown))
        window.makeKeyAndVisible()
        await settle()

        try await tap("New side chat")

        // In the test runner iOS's bar gives its buttons no names: the side chat is known by its title in the bar.
        XCTAssertEqual(barTitles(), ["New side chat"], "the side chat did not open")
        // What its back button does (in the runner iOS's bar does not act on a tap; the journeys tap it).
        shown.path = []
        for _ in 0..<5 { await settle() }
        XCTAssertEqual(barTitles(), ["Side chats"], "not back on the list")
        XCTAssertNotNil(element("New side chat"), "not back on the list: \(labels())")
    }
}

extension SideSheetTests {
    // The top of the list and of a side chat is iOS's own navigation bar, which draws a sheet's top as Apple's rule
    // has it: its buttons round and sharing the centre of the sheet's rounded corners, the title in the middle
    // (design/sheets; the owner, question 66). The test runner draws no sheet, and its bar is laid out for a whole
    // screen instead: that the circles follow the corners, the side chats journeys measure in the running app.

    private func barViews() -> [UIView] {
        func all(_ view: UIView) -> [UIView] { [view] + view.subviews.flatMap(all) }
        return all(window).filter { $0 is UINavigationBar && !$0.isHidden }.flatMap(all)
    }

    /// The titles iOS's navigation bars show now.
    func barTitles() -> [String] {
        barViews().compactMap { ($0 as? UILabel)?.text }.filter { !$0.isEmpty }
    }

    /// The title iOS's navigation bar shows over the sheet, and whether it stands in the middle.
    private func assertTitleInTheMiddleOfIOSsBar(_ title: String, file: StaticString = #filePath, line: UInt = #line) throws {
        func all(_ view: UIView) -> [UIView] { [view] + view.subviews.flatMap(all) }
        let views = all(window)
        let bar = try XCTUnwrap(views.first { $0 is UINavigationBar }, "no navigation bar", file: file, line: line)
        let label = try XCTUnwrap(all(bar).compactMap { $0 as? UILabel }.first { $0.text == title },
                                  "the bar does not show \(title)", file: file, line: line)
        let frame = label.convert(label.bounds, to: window)
        XCTAssertEqual(frame.midX, window.bounds.midX, accuracy: 1, "\(title) is not in the middle: \(frame)",
                       file: file, line: line)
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

    func testTheListsTitleStandsInTheMiddleOfIOSsOwnBar() async throws {
        for size in [DynamicTypeSize.large, .accessibility5] {
            await showSheet(size: size)
            try assertTitleInTheMiddleOfIOSsBar("Side chats")
        }
    }

    func testASideChatsNameStandsInTheMiddleOfIOSsOwnBar() async throws {
        for size in [DynamicTypeSize.large, .accessibility5] {
            await showSheet(SideChat(id: "a", title: "Plan the week"), size: size)
            try assertTitleInTheMiddleOfIOSsBar("Plan the week")
        }
    }
}

/// Which side chat the sheet shows, for a test to change as the back button does.
@Observable @MainActor private final class SheetPath {
    var path: [SideChat]
    init(_ path: [SideChat] = []) { self.path = path }
}

/// The side chats sheet's content with a place of its own, as the sheet holds it.
private struct SheetHost: View {
    var sides: SideChatsModel
    @State private var shown: SheetPath

    init(sides: SideChatsModel, start: [SideChat] = [], shown: SheetPath? = nil) {
        self.sides = sides
        _shown = State(initialValue: shown ?? SheetPath(start))
    }

    var body: some View {
        @Bindable var shown = shown
        SideChatsSheet(sides: sides, path: $shown.path) {}
    }
}
