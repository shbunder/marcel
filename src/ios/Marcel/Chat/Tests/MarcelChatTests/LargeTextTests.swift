import MarcelCore
import PixelKit
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// Large text (MAR-99): what does not fit scrolls, and nothing is squeezed or covered. Measured on the real screens in a
/// window, because the pictures draw a view as tall as it likes and so never show what a short sheet does to it.
@MainActor
final class LargeTextTests: XCTestCase {
    private var window: UIWindow?

    override func tearDown() async throws {
        window?.isHidden = true
        window = nil
    }

    /// Shows `view` in a window of this height and returns its scroll view, or nil when it has none.
    private func scrollView(of view: some View, height: CGFloat) -> UIScrollView? {
        window?.isHidden = true
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: height))
        let host = UIHostingController(rootView: view)
        window.rootViewController = host
        window.makeKeyAndVisible()
        self.window = window
        host.view.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        func find(_ view: UIView) -> UIScrollView? {
            (view as? UIScrollView) ?? view.subviews.lazy.compactMap(find).first
        }
        return find(host.view)
    }

    /// How tall `view` is when nothing limits it.
    private func wanted(_ view: some View) -> CGFloat {
        UIHostingController(rootView: view)
            .sizeThatFits(in: CGSize(width: 390, height: CGFloat.greatestFiniteMagnitude)).height
    }

    private let phone = PairedBackend(address: URL(string: "https://marcel.example")!)

    func testTheSheetGivesEveryRowItsFullHeightAndScrollsAtEveryTextSize() throws {
        // Half an iPhone 17's screen: what the sheet gets before it is measured.
        let half: CGFloat = 400
        for size in DynamicTypeSize.allCases {
            let connections = ConnectionsModel(client: HandConnections())
            let sheet = PhoneSheet(name: "Juno", phone: phone, connections: connections, disconnect: {})
                .dynamicTypeSize(size)
            let rows = PhoneSheetRow.rows(phone: phone, connectionsLine: connections.sheetLine)
            XCTAssertEqual(rows.count, 4)
            let content = PhoneSheetContent(name: "Juno", rows: rows, close: {}, tap: { _ in }).dynamicTypeSize(size)
            let scroll = try XCTUnwrap(scrollView(of: sheet, height: half), "\(size): the sheet cannot scroll")
            XCTAssertEqual(scroll.contentSize.height, wanted(content), accuracy: 1, "\(size): the rows are squeezed")
            XCTAssertTrue(scroll.isScrollEnabled, "\(size)")
        }
    }

    func testTheSheetIsAsTallAsItsContentOnceMeasured() {
        XCTAssertEqual(PhoneSheet.detents(height: 312), [.height(312)])
        XCTAssertEqual(PhoneSheet.detents(height: nil), [.medium])
    }

    func testEveryRowThatOpensSomethingDoesSoAtTheLargestText() {
        var tapped: [PhoneSheetRow.ID] = []
        let rows = PhoneSheetRow.rows(phone: phone, connectionsLine: "Your sign-ins")
        let found = VoiceOverTree.elements(of: PhoneSheetContent(name: "Juno", rows: rows, close: {}) { tapped.append($0) }
            .dynamicTypeSize(.accessibility5))
        for title in ["Connections", "Settings", "Disconnect this phone"] {
            XCTAssertEqual(found.first { $0.isButton && $0.label.hasPrefix(title) }?.activate(), true, title)
        }
        XCTAssertEqual(tapped, [.connections, .settings, .disconnect])
    }

    private func page(_ connection: Connection, _ size: DynamicTypeSize) async throws -> (UIScrollView, ConnectionPage) {
        let client = HandConnections()
        client.listIs([connection])
        let model = ConnectionsModel(client: client)
        await model.load()
        let screen = ConnectionDetailScreen(model: model, id: connection.id, back: {}, openForm: {}).dynamicTypeSize(size)
        return (try XCTUnwrap(scrollView(of: screen, height: 800)), try XCTUnwrap(model.page(connection.id)))
    }

    /// At an ordinary size the buttons stand still at the foot of the page. Large ones would cover most of it, so they
    /// scroll along, under the text.
    func testOnAConnectionsPageLargeButtonsScrollAlongInsteadOfCoveringTheText() async throws {
        for connection in [Sample.vault, Sample.make("vault", .on)] {
            let (ordinary, _) = try await page(connection, .large)
            XCTAssertGreaterThan(ordinary.adjustedContentInset.bottom, 52, "\(connection.state)")
            for size in DynamicTypeSize.allCases where size.isAccessibilitySize {
                let (large, shown) = try await page(connection, size)
                XCTAssertLessThan(large.adjustedContentInset.bottom, 40, "\(connection.state), \(size)")
                let text = wanted(ConnectionDetailContent(page: shown).padding(ConnectionMetrics.inset).dynamicTypeSize(size))
                let buttons = wanted(ConnectionButtons(page: shown) { _ in }.padding(ConnectionMetrics.inset)
                    .dynamicTypeSize(size))
                XCTAssertGreaterThanOrEqual(large.contentSize.height + 1, text + buttons,
                                            "\(connection.state), \(size): the buttons are not on the page")
            }
        }
    }

    /// Scrolls the step down, moves on, and checks the next step opens at its top (MAR-105): the position of the step
    /// before must not carry over.
    func testEachStepOfCreatingOpensAtItsTopAtEveryTextSize() async throws {
        for size in DynamicTypeSize.allCases {
            let model = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
            let create = CreateMarcel(model: model)
            let screen = CreateMarcelScreen(create: create) {}.dynamicTypeSize(size)
            _ = try XCTUnwrap(scrollView(of: screen, height: 400), "\(size): no scroll view")
            // The scroll view on screen now: a step may replace it, so it is looked up again each time.
            func onScreen() throws -> UIScrollView {
                func find(_ view: UIView) -> UIScrollView? {
                    (view as? UIScrollView) ?? view.subviews.lazy.compactMap(find).first
                }
                let root = try XCTUnwrap(window?.rootViewController?.view)
                return try XCTUnwrap(find(root), "\(size): no scroll view")
            }
            func scrollToBottom() throws {
                let scroll = try onScreen()
                scroll.setContentOffset(CGPoint(x: 0, y: scroll.contentSize.height), animated: false)
                RunLoop.main.run(until: Date().addingTimeInterval(0.2))
            }
            func settle() {
                window?.layoutIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.3))
            }

            try scrollToBottom()
            await create.next()
            settle()
            XCTAssertEqual(create.part, .name, "\(size)")
            var scroll = try onScreen()
            XCTAssertEqual(scroll.contentOffset.y, -scroll.adjustedContentInset.top, accuracy: 1,
                           "\(size): step 2 opened scrolled down")

            try scrollToBottom()
            model.name = "Juno"
            await create.next()
            settle()
            XCTAssertEqual(create.part, .tone, "\(size)")
            scroll = try onScreen()
            XCTAssertEqual(scroll.contentOffset.y, -scroll.adjustedContentInset.top, accuracy: 1,
                           "\(size): step 3 opened scrolled down")
        }
    }

    /// Where the screen reports its parts, in window points: "field", "reason" and "buttons" (MAR-106).
    private final class Layout {
        var boxes: [String: CGRect] = [:]
    }

    /// With the keyboard up (MAR-106) the area above it is about 540 points on an iPhone 17. A name too long for the
    /// backend shows its reason. At every text size, on both screens, the name field and the whole reason must be on
    /// the screen above the buttons, not behind them.
    func testWithTheKeyboardUpTheNameAndItsReasonAreAboveTheButtonsAtEveryTextSize() async throws {
        let keyboardUp: CGFloat = 540
        for size in DynamicTypeSize.allCases {
            let model = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
            let create = CreateMarcel(model: model)
            await create.next()
            model.name = String(repeating: "a", count: 31)
            let layout = Layout()
            let report: (String, CGRect) -> Void = { layout.boxes[$0] = $1 }
            let screens: [(String, AnyView)] = [
                ("Create your Marcel", AnyView(CreateMarcelScreen(create: create) {}
                    .dynamicTypeSize(size).environment(\.reportNameLayout, report))),
                ("Settings", AnyView(SettingsPartScreen(part: .name, model: model) {}
                    .dynamicTypeSize(size).environment(\.reportNameLayout, report))),
            ]
            for (label, screen) in screens {
                layout.boxes = [:]
                let scroll = try XCTUnwrap(scrollView(of: screen, height: keyboardUp), "\(label) \(size): no scroll view")
                try await Task.sleep(nanoseconds: 300_000_000)
                let host = try XCTUnwrap(self.window)
                let shown = scroll.convert(scroll.bounds, to: host)
                let buttons = try XCTUnwrap(layout.boxes["buttons"], "\(label) \(size): the buttons were not reported")
                // What the buttons cover starts at their top: nothing of the content may reach below it.
                for part in ["field", "reason"] {
                    let box = try XCTUnwrap(layout.boxes[part], "\(label) \(size): the \(part) was not reported")
                    XCTAssertGreaterThanOrEqual(box.minY, shown.minY - 1, "\(label) \(size): the \(part) is above the screen")
                    XCTAssertLessThanOrEqual(box.maxY, buttons.minY + 1, "\(label) \(size): the \(part) is behind the buttons")
                }
            }
        }
    }
}
