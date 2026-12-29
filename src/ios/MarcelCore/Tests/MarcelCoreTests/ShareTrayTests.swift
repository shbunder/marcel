import Foundation
import XCTest

@testable import MarcelCore

/// What "Ask Marcel" in the share sheet hands to the app (MAR-233): the extension puts it in the tray, the app takes it
/// out once, in the order it was shared.
final class ShareTrayTests: XCTestCase {
    private var folder: URL!
    private var tray: ShareTray!

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appending(path: "ShareTrayTests-\(UUID().uuidString)")
        tray = ShareTray(folder: folder)
    }

    override func tearDown() {
        try? FileManager.default.removeItem(at: folder)
    }

    func testWhatWasSharedComesOutOnceAsItWent() throws {
        let pdf = Data("%PDF-1.4".utf8)
        try tray.put([.text("Look at this"), .link(URL(string: "https://example.org/recipe")!),
                      .file(pdf, type: "com.adobe.pdf", name: "Menu.pdf")])

        XCTAssertEqual(tray.take(), [.text("Look at this"), .link(URL(string: "https://example.org/recipe")!),
                                     .file(pdf, type: "com.adobe.pdf", name: "Menu.pdf")])
        XCTAssertEqual(tray.take(), [], "taken once")
    }

    func testTwoSharesComeOutInTheOrderTheyWereMade() throws {
        try tray.put([.text("first")])
        try tray.put([.text("second")])

        XCTAssertEqual(tray.take(), [.text("first"), .text("second")])
    }

    func testAnEmptyTrayGivesNothing() {
        XCTAssertEqual(tray.take(), [])
    }

    func testNothingSharedLeavesNothing() throws {
        try tray.put([])
        let left = (try? FileManager.default.contentsOfDirectory(atPath: folder.path())) ?? []
        XCTAssertEqual(left, [])
    }

    func testAShareThatCannotBeReadIsDroppedAndTheRestComes() throws {
        try tray.put([.text("good")])
        try Data("not json".utf8).write(to: folder.appending(path: "0000-broken.share"))

        XCTAssertEqual(tray.take(), [.text("good")])
        XCTAssertTrue(try FileManager.default.contentsOfDirectory(atPath: folder.path()).isEmpty)
    }

    func testTheTrayIsInTheAppGroupBothTargetsCarry() {
        XCTAssertEqual(ShareTray.appGroup, UserDefaultsWidgetShelf.appGroup)
        XCTAssertEqual(ShareTray.opensApp, URL(string: "marcel://share"))
    }
}
