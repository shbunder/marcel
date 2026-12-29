import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// The side chats are a place of the bar (ADR-030): a page under the avatar, with the conversation kept where it was
/// behind it, and has every message when the member goes back, also those that came meanwhile. One side chat comes as
/// a sheet, under the avatar.
@MainActor
final class SideSheetTests: XCTestCase {
    /// A side chats backend that names a side chat after its first message, as marcel-agent does.
    final class NoSideChats: SideChatsClient, @unchecked Sendable {
        var chats: [SideChat] = []
        /// The name the next side chat gets once something is said in it.
        var nameGiven: String?
        func list() async throws -> [SideChat] {
            if let nameGiven, !chats.isEmpty { chats[0].title = nameGiven }
            return chats
        }
        func start() async throws -> SideChat {
            let chat = SideChat(id: "new", title: nil)
            chats.insert(chat, at: 0)
            return chat
        }
        func delete(_ id: String) async throws {}
        func sendToConversation(_ text: String, from id: String) async throws {}
        func sentToConversation(from id: String) async throws -> [String] { [] }
    }

    private var transport: HandTransport!
    private var model: ChatModel!
    private var window: UIWindow!
    private var feed: UIScrollView!
    private var sides: SideChatsModel!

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
        sides = SideChatsModel(client: NoSideChats()) { _ in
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
        let button = try XCTUnwrap(VoiceOverTree.elements(in: window).first { $0.label == name && $0.isButton },
                                   "no button \(name) on screen: \(labels())")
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

    func testTheBarOpensThePageAndGoingBackFindsTheConversationWhereItWas() async throws {
        try await open()
        feed.setContentOffset(CGPoint(x: 0, y: feed.contentOffset.y - 300), animated: false)
        await settle()
        let reading = feed.contentOffset.y

        try await tap("Side chats")

        XCTAssertNil(window.rootViewController?.presentedViewController, "the page is a place, not a sheet")
        XCTAssertNotNil(element("New side chat"), "not on the page Side chats: \(labels())")
        let place = VoiceOverTree.elements(in: window).first { $0.label == "Side chats" && $0.isButton }
        XCTAssertEqual(place?.isSelected, true, "the bar does not show the side chats as the place")
        XCTAssertFalse(labels().contains { $0.hasPrefix("Message 12.") }, "VoiceOver still reads the conversation")
        XCTAssertNil(element("Message to Marcel"), "the message box is still there")

        try await tap("Conversation")

        XCTAssertEqual(feed.alpha, 1)
        XCTAssertEqual(feed.contentOffset.y, reading, accuracy: 1, "the conversation moved")
        XCTAssertEqual(element("Conversation")?.isSelected, true)
    }

    /// The animal stands on top of the page Side chats too, and a tap on it opens "Your Marcel" (ADR-030).
    func testTheAnimalIsOnTopOfThePageSideChatsAndOpensYourMarcel() async throws {
        try await open()
        try await tap("Side chats")

        let animal = try XCTUnwrap(element("Marcel"), "no animal on the page: \(labels())")
        let heading = try XCTUnwrap(element("Side chats", heading: true), "no heading Side chats: \(labels())")
        XCTAssertEqual(animal.hint, ChatAvatarButton.hint)
        XCTAssertLessThan(frame(of: animal).midY, frame(of: heading).midY, "the animal is not on top")

        XCTAssertEqual(animal.activate(), true)
        for _ in 0..<5 { await settle() }
        XCTAssertNotNil(window.rootViewController?.presentedViewController, "Your Marcel did not open")
    }

    func testAMessageThatComesWhileThePageShowsIsReadWhenTheMemberGoesBack() async throws {
        try await open()
        try await tap("Side chats")

        transport.conversationIs(old + [ChatMessage(id: "note", author: .marcel, text: "The bins go out tonight.")])
        await model.reload()
        await settle()
        try await tap("Conversation")

        XCTAssertTrue(labels().contains { $0.hasPrefix("The bins go out tonight.") }, "the note is not read by VoiceOver")
    }

    /// A side chat's sheet reaches up to just under the avatar, and never lower than half the screen (a very tall avatar
    /// line at the largest text size).
    func testTheSheetStandsUnderTheAvatar() {
        XCTAssertEqual(SideChatSheet.height(screen: 852, avatarEnd: 160), 692)
        XCTAssertEqual(SideChatSheet.height(screen: 852, avatarEnd: 600), 426)
    }

    /// "New side chat" opens the new side chat as a sheet over the page, and the screen keeps answering (SIDE-1b).
    func testANewSideChatOpensAsASheetWithoutTheScreenFreezing() async throws {
        let freezeGuard = FreezeGuard(name)
        defer { freezeGuard.stop() }
        try await open()
        try await tap("Side chats")

        try await tap("New side chat")

        XCTAssertNotNil(window.rootViewController?.presentedViewController, "the side chat did not open as a sheet")
    }
}

extension SideSheetTests {
    // The top of a side chat is iOS's own navigation bar, which draws a sheet's top as Apple's rule has it: its buttons
    // round and sharing the centre of the sheet's rounded corners, the title in the middle (design/sheets; the owner,
    // question 66). The test runner draws no sheet, and its bar is laid out for a whole screen instead: that the circles
    // follow the corners, the side chats journeys measure in the running app.

    private func element(_ name: String, heading: Bool) -> VoiceOverTree.Element? {
        VoiceOverTree.elements(in: window).first { $0.label == name && $0.isHeader == heading }
    }

    private func frame(of element: VoiceOverTree.Element) -> CGRect {
        element.object.accessibilityFrame
    }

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

    /// One side chat's sheet content, in a window of its own as the sheet holds it.
    private func showSheet(_ chat: SideChat, client: NoSideChats = NoSideChats(), size: DynamicTypeSize = .large,
                           transport: any ChatTransport = CannedTransport(thinking: .zero, between: .zero)) async -> SideChatsModel {
        let sides = SideChatsModel(client: client) { _ in ChatModel(transport: transport, unsent: MemoryUnsentStore()) }
        window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 700))
        window.rootViewController = UIHostingController(
            rootView: SideChatSheet(chat: chat, model: sides.chat(chat), sides: sides, back: {}, deleted: {})
                .dynamicTypeSize(size))
        window.makeKeyAndVisible()
        await settle()
        return sides
    }

    func testASideChatsNameStandsInTheMiddleOfIOSsOwnBar() async throws {
        for size in [DynamicTypeSize.large, .accessibility5] {
            _ = await showSheet(SideChat(id: "a", title: "Plan the week"), size: size)
            try assertTitleInTheMiddleOfIOSsBar("Plan the week")
        }
    }

    /// MAR-346 (was MAR-353): after the first answer in a new side chat its header shows the name the backend gave it,
    /// the one the list shows, without leaving the side chat.
    func testANewSideChatsHeaderTakesItsNameAfterTheFirstAnswer() async throws {
        let client = NoSideChats()
        let started = try await client.start()
        let sides = await showSheet(started, client: client)
        await sides.reload()
        await settle()
        XCTAssertEqual(barTitles(), ["New side chat"])

        client.nameGiven = "Plan the week"
        let chat = sides.chat(started)
        chat.draft = "Plan the week"
        _ = chat.send()
        for _ in 0..<40 where barTitles() != ["Plan the week"] { await settle() }

        XCTAssertEqual(barTitles(), ["Plan the week"], "the header still says what it said when it was opened")
        XCTAssertEqual(sides.chats.first?.title, "Plan the week", "the list shows the same name")
    }
}
