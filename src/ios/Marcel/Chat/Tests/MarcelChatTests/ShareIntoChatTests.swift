import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// "Ask Marcel" in another app's share sheet (MAR-233): words and links stand in the message box, photos and PDFs wait
/// above it as the plus's do. Nothing is sent by itself.
@MainActor
final class ShareIntoChatTests: XCTestCase {
    private var model: ChatModel!
    private var transport: HandTransport!

    override func setUp() async throws {
        transport = HandTransport()
        model = ChatModel(transport: transport, unsent: MemoryUnsentStore())
    }

    func testASharedLinkStandsInTheMessageBoxAndIsNotSent() {
        let inbox = AskInbox()
        inbox.share([.link(URL(string: "https://example.org/recipe")!)])

        XCTAssertTrue(inbox.deliver(to: model))

        XCTAssertEqual(model.draft, "https://example.org/recipe")
        XCTAssertTrue(transport.sent.isEmpty)
        XCTAssertTrue(model.canSend)
    }

    func testWordsAndALinkSharedTogetherStandOneALine() {
        let inbox = AskInbox()
        inbox.share([.text("Pasta with lemon"), .link(URL(string: "https://example.org/recipe")!)])
        inbox.deliver(to: model)

        XCTAssertEqual(model.draft, "Pasta with lemon\nhttps://example.org/recipe")
    }

    func testTheSameLinkSharedAsWordsToStandsOnce() {
        let inbox = AskInbox()
        inbox.share([.link(URL(string: "https://example.org/a")!), .text("https://example.org/a")])
        inbox.deliver(to: model)

        XCTAssertEqual(model.draft, "https://example.org/a")
    }

    func testASharedPhotoWaitsAboveTheFieldAsAJPEG() throws {
        let inbox = AskInbox()
        inbox.share([.file(try png(), type: "public.png", name: "IMG_0001.PNG")])

        XCTAssertTrue(inbox.deliver(to: model))

        XCTAssertEqual(model.attachments.map(\.mediaType), ["image/jpeg"])
        XCTAssertEqual(model.draft, "")
        XCTAssertTrue(transport.sent.isEmpty)
        XCTAssertTrue(model.canSend, "a photo alone can be sent")
    }

    func testASharedPDFWaitsAboveTheFieldByItsName() {
        let inbox = AskInbox()
        let pdf = Data("%PDF-1.4 menu".utf8)
        inbox.share([.file(pdf, type: "com.adobe.pdf", name: "Menu.pdf")])
        inbox.deliver(to: model)

        XCTAssertEqual(model.attachments.map(\.mediaType), ["application/pdf"])
        XCTAssertEqual(model.attachments.first?.data, pdf)
        XCTAssertEqual(model.attachments.first?.title, "Menu.pdf")
    }

    func testAPhotoThatCannotBeReadSaysSo() {
        let inbox = AskInbox()
        inbox.share([.file(Data("no picture".utf8), type: "public.jpeg", name: nil)])
        inbox.deliver(to: model)

        XCTAssertTrue(model.attachments.isEmpty)
        XCTAssertEqual(model.attachmentProblem, AttachmentMaking.unreadable)
    }

    func testAFileTooLargeIsRefusedInTheBackendsWords() {
        let inbox = AskInbox()
        inbox.share([.file(Data(count: Attachment.largest + 1), type: "com.adobe.pdf", name: "Big.pdf")])
        inbox.deliver(to: model)

        XCTAssertTrue(model.attachments.isEmpty)
        XCTAssertEqual(model.attachmentProblem, Attachment.tooLarge)
    }

    func testWhatWasSharedIsDeliveredOnce() {
        let inbox = AskInbox()
        inbox.share([.text("Once"), .file(Data("%PDF".utf8), type: "com.adobe.pdf", name: "a.pdf")])
        XCTAssertTrue(inbox.deliver(to: model))
        XCTAssertFalse(inbox.deliver(to: model))
        XCTAssertEqual(model.attachments.count, 1)
        XCTAssertEqual(model.draft, "Once")
    }

    func testNothingSharedIsNothingToDeliver() {
        let inbox = AskInbox()
        inbox.share([.text("  ")])
        XCTAssertFalse(inbox.deliver(to: model))
    }

    func testTheInboxTakesWhatTheTrayHolds() throws {
        let folder = FileManager.default.temporaryDirectory.appending(path: "ShareIntoChat-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        let tray = ShareTray(folder: folder)
        try tray.put([.link(URL(string: "https://example.org")!)])

        let inbox = AskInbox()
        inbox.take(from: tray)
        inbox.deliver(to: model)

        XCTAssertEqual(model.draft, "https://example.org")
        XCTAssertEqual(tray.take(), [], "the tray is empty once taken")
    }

    // MARK: The conversation on screen

    func testTheConversationTakesAPhotoSharedWhileItIsOpen() async throws {
        let inbox = AskInbox()
        let yours = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 402, height: 874))
        window.rootViewController = UIHostingController(rootView: ChatScreen(model: model, yours: yours, inbox: inbox))
        window.makeKeyAndVisible()
        defer { window.isHidden = true }

        inbox.share([.file(try png(), type: "public.png", name: nil)])
        await until("the shared photo waits above the field") { model.attachments.count == 1 }
        XCTAssertTrue(transport.sent.isEmpty, "nothing is sent by itself")
    }

    private func png() throws -> Data {
        let image = UIGraphicsImageRenderer(size: CGSize(width: 40, height: 30)).image { context in
            UIColor.orange.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 40, height: 30))
        }
        return try XCTUnwrap(image.pngData())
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
