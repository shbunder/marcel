import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// MAR-229: a picture Marcel showed is drawn under its reply, opens full screen, and can be saved to Photos or shared.
@MainActor
final class PictureTests: XCTestCase {
    private var window: UIWindow?

    override func tearDown() async throws {
        window?.rootViewController?.presentedViewController?.dismiss(animated: false)
        window?.isHidden = true
        window = nil
    }

    private let chart = Picture(name: "week.svg", address: "/files/outputs/week.svg?as=png")!

    /// A small bar chart, the same on every run.
    static func chartImage() -> UIImage {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        return UIGraphicsImageRenderer(size: CGSize(width: 300, height: 180), format: format).image { context in
            UIColor.white.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 300, height: 180))
            let bars: [(CGFloat, UIColor)] = [(60, .systemTeal), (120, .systemPink), (90, .systemOrange),
                                              (150, .systemGreen), (40, .systemIndigo)]
            for (index, (height, colour)) in bars.enumerated() {
                colour.setFill()
                context.fill(CGRect(x: 20 + CGFloat(index) * 55, y: 170 - height, width: 40, height: height))
            }
        }
    }

    /// Shows `view` in a window of its own and returns what VoiceOver reads on it once it has settled.
    private func show<V: View>(_ view: V, settle: TimeInterval = 0.3) -> (UIViewController, [VoiceOverTree.Element]) {
        let host = UIHostingController(rootView: view)
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 844))
        window.rootViewController = host
        window.makeKeyAndVisible()
        self.window = window
        host.view.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(settle))
        return (host, VoiceOverTree.elements(in: host.view))
    }

    private func wait(_ what: String, timeout: TimeInterval = 5, _ condition: () -> Bool) {
        let end = Date().addingTimeInterval(timeout)
        while !condition(), Date() < end { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
        XCTAssertTrue(condition(), "\(what) never happened")
    }

    // MARK: Snapshots

    func testAPictureUnderAReplyLooksRightInLightAndDark() {
        let row = VStack(alignment: .leading, spacing: 6) {
            MarcelReply(text: "Here is your week: most of it is on Thursday.", work: nil, jobLines: [])
            PictureCard(picture: chart, image: Self.chartImage())
        }
        Snapshot.assert(row, named: "PictureReply", variants: [.light, .dark])
    }

    func testAPictureFullScreenLooksRightInLightAndDark() {
        let screen = PictureScreen(picture: chart, image: Self.chartImage(), close: {}).frame(height: 700)
        Snapshot.assert(screen, named: "PictureScreen", variants: [.light, .dark], padding: 0)
    }

    // MARK: In the conversation

    func testAReplyWithAPictureFetchesItFromTheBackend() {
        let png = Self.chartImage().pngData()!
        let asked = Asked()
        let loader = PictureLoader { address in
            asked.add(address)
            return png
        }
        let reply = MarcelReply(text: "Here.", work: nil, jobLines: [], pictures: [chart])
        let (host, _) = show(reply.environment(\.pictures, loader))

        wait("the picture shows") { VoiceOverTree.elements(in: host.view).contains { $0.label == "Picture week.svg" } }
        XCTAssertEqual(asked.all, ["/files/outputs/week.svg?as=png"])
    }

    func testAPictureThatDoesNotLoadCanBeTriedAgain() {
        let tries = Asked()
        let png = Self.chartImage().pngData()!
        let loader = PictureLoader { address in
            tries.add(address)
            if tries.all.count == 1 { throw TransportError.unreachable }
            return png
        }
        let (host, _) = show(PictureCard(picture: chart).environment(\.pictures, loader))

        var again: VoiceOverTree.Element? {
            VoiceOverTree.elements(in: host.view).first { $0.label == "The picture did not load. Try again" }
        }
        wait("the failure shows") { again != nil }
        again?.activate()

        wait("the picture shows") { VoiceOverTree.elements(in: host.view).contains { $0.label == "Picture week.svg" } }
        XCTAssertEqual(tries.all.count, 2)
    }

    func testAFileThatIsNoPictureIsShownAsNotLoaded() {
        let loader = PictureLoader { _ in Data("not a png".utf8) }
        let (host, _) = show(PictureCard(picture: chart).environment(\.pictures, loader))

        wait("the failure shows") {
            VoiceOverTree.elements(in: host.view).contains { $0.label == "The picture did not load. Try again" }
        }
    }

    func testAPictureFetchedOnceIsNotFetchedAgain() async throws {
        let asked = Asked()
        let loader = PictureLoader { address in
            asked.add(address)
            return Data("png".utf8)
        }

        _ = try await loader.png(at: "/files/outputs/a.png")
        let again = try await loader.png(at: "/files/outputs/a.png")
        _ = try await loader.png(at: "/files/outputs/b.png")

        XCTAssertEqual(again, Data("png".utf8))
        XCTAssertEqual(asked.all, ["/files/outputs/a.png", "/files/outputs/b.png"])
    }

    // MARK: Full screen, saved and shared

    func testTappingAPictureOpensItFullScreenWithSaveAndShare() throws {
        let (host, found) = show(PictureCard(picture: chart, image: Self.chartImage()))
        let picture = try XCTUnwrap(found.first { $0.label == "Picture week.svg" })
        XCTAssertTrue(picture.isButton)
        XCTAssertEqual(picture.hint, "Opens it full screen, to save or share it")

        picture.activate()

        wait("the full screen opens") { host.presentedViewController != nil }
        let full = try XCTUnwrap(host.presentedViewController)
        wait("its buttons show") { VoiceOverTree.elements(in: full.view).contains { $0.label == "Share" } }
        let labels = VoiceOverTree.elements(in: full.view).filter(\.isButton).map(\.label)
        XCTAssertEqual(labels, ["Close", "Save to Photos", "Share"])
    }

    func testShareOpensTheShareSheetWithThePictureAsAPngNamedAfterIt() throws {
        let (host, found) = show(PictureScreen(picture: chart, image: Self.chartImage(), close: {}))
        let share = try XCTUnwrap(found.first { $0.label == "Share" })

        share.activate()

        wait("the share sheet opens") { host.presentedViewController is UIActivityViewController }
        let file = try XCTUnwrap(PictureActions.file(of: Self.chartImage(), named: "trips/week.svg"))
        XCTAssertEqual(file.lastPathComponent, "week.png")
        XCTAssertNotNil(UIImage(contentsOfFile: file.path))
    }

    func testCloseClosesTheFullScreen() throws {
        var closed = 0
        let (_, found) = show(PictureScreen(picture: chart, image: Self.chartImage(), close: { closed += 1 }))

        try XCTUnwrap(found.first { $0.label == "Close" }).activate()

        XCTAssertEqual(closed, 1)
    }

    func testNothingIsSharedFromAViewNotOnScreen() {
        XCTAssertNil(PictureActions.share(Self.chartImage(), named: "a.png", from: UIView()))
        XCTAssertNil(PictureActions.share(Self.chartImage(), named: "a.png", from: nil))
    }
}

/// What a loader was asked for, from any thread.
private final class Asked: @unchecked Sendable {
    private let lock = NSLock()
    private var asked: [String] = []

    func add(_ address: String) { lock.withLock { asked.append(address) } }
    var all: [String] { lock.withLock { asked } }
}
