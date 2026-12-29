import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// Large text (MAR-99): what does not fit scrolls, and nothing is squeezed or covered. Measured on the real screens in a
/// window, because the pictures draw a view as tall as it likes and so never show what a short sheet does to it.
/// `InDutchTests` runs every one of them again in Dutch, which is about a fifth longer (MAR-250).
@MainActor
class LargeTextTests: XCTestCase {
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
        for title in ["Connections", "Settings", "Disconnect this phone"].map({ String(localized: String.LocalizationValue($0), bundle: AppLanguage.bundle) }) {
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

    /// The room a scroll view leaves above its text: its top inset, without the window's own top edge.
    private func roomAbove(_ scroll: UIScrollView) -> CGFloat {
        scroll.adjustedContentInset.top - (window?.safeAreaInsets.top ?? 0)
    }

    private func signInForm(_ size: DynamicTypeSize) async throws -> (UIScrollView, SignInForm) {
        let client = HandConnections()
        client.listIs([Sample.vault])
        let model = ConnectionsModel(client: client)
        await model.load()
        let screen = SignInFormScreen(model: model, id: "vault", back: {}, close: {}).dynamicTypeSize(size)
        let form = try XCTUnwrap(model.form("vault"))
        return (try XCTUnwrap(scrollView(of: screen, height: 800)), form)
    }

    /// The form at an ordinary size keeps "Connect" at the foot. At the largest sizes it scrolls along under the fields,
    /// so it never lies over them.
    func testOnTheSignInFormLargeButtonsScrollAlongInsteadOfCoveringTheFields() async throws {
        let (ordinary, _) = try await signInForm(.large)
        XCTAssertGreaterThan(ordinary.adjustedContentInset.bottom, 52, "the button no longer stays at the foot")
        for size in DynamicTypeSize.allCases where size.isAccessibilitySize {
            let (large, form) = try await signInForm(size)
            XCTAssertLessThan(large.adjustedContentInset.bottom, 40, "\(size): the button lies over the form")
            let text = wanted(SignInFormContent(form: form).padding(ConnectionMetrics.inset).dynamicTypeSize(size))
            let button = wanted(SignInFormButton(form: form).padding(ConnectionMetrics.inset).dynamicTypeSize(size))
            XCTAssertGreaterThanOrEqual(large.contentSize.height + 1, text + button,
                                        "\(size): the form or its button is squeezed")
        }
    }

    /// The round Back button stays up top at ordinary sizes. At the largest it scrolls with the text, so the text never
    /// runs under it.
    func testTheSignInFormsBackButtonScrollsAwayAtTheLargestSizes() async throws {
        let (ordinary, _) = try await signInForm(.large)
        XCTAssertGreaterThan(roomAbove(ordinary), 40,
                             "the Back button no longer has its own place")
        for size in DynamicTypeSize.allCases where size.isAccessibilitySize {
            let (large, _) = try await signInForm(size)
            XCTAssertLessThan(roomAbove(large), 1,
                              "\(size): the Back button lies over the text")
        }
    }

    /// The same on a connection's page: its Back button scrolls away at the largest sizes instead of covering the text.
    func testTheConnectionPagesBackButtonScrollsAwayAtTheLargestSizes() async throws {
        let (ordinary, _) = try await page(Sample.vault, .large)
        XCTAssertGreaterThan(roomAbove(ordinary), 40,
                             "the Back button no longer has its own place")
        for size in DynamicTypeSize.allCases where size.isAccessibilitySize {
            let (large, _) = try await page(Sample.vault, size)
            XCTAssertLessThan(roomAbove(large), 1,
                              "\(size): the Back button lies over the text")
        }
    }

    /// Each field is at least as tall as its own text, at every size.
    func testEachSignInFieldIsAsTallAsItsTextAtTheLargestSize() async throws {
        let (_, form) = try await signInForm(.accessibility5)
        window?.isHidden = true
        let host = UIHostingController(rootView: SignInFormContent(form: form).dynamicTypeSize(.accessibility5))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 800))
        window.rootViewController = host
        window.makeKeyAndVisible()
        self.window = window
        host.view.layoutIfNeeded()
        try await Task.sleep(for: .milliseconds(300))
        func fields(_ view: UIView) -> [UITextField] {
            ((view as? UITextField).map { [$0] } ?? []) + view.subviews.flatMap(fields)
        }
        let found = fields(host.view)
        XCTAssertFalse(found.isEmpty)
        for field in found {
            XCTAssertGreaterThanOrEqual(field.bounds.height + 0.5, field.intrinsicContentSize.height,
                                        "a field is shorter than its text")
        }
    }

    /// The sheet that asks before switching off has its text and three buttons in a scroll view at every size, so nothing
    /// is squeezed when the text is large.
    func testTheSwitchOffSheetScrollsAtEveryTextSize() async throws {
        let client = HandConnections()
        client.listIs([Sample.make("vault", .on)])
        let model = ConnectionsModel(client: client)
        await model.load()
        let sheet = try XCTUnwrap(model.switchOffSheet("vault"))
        for size in DynamicTypeSize.allCases {
            let view = SwitchOffSheetView(sheet: sheet, model: model, id: "vault", close: {}).dynamicTypeSize(size)
            let scroll = try XCTUnwrap(scrollView(of: view, height: 400), "\(size): the sheet cannot scroll")
            XCTAssertTrue(scroll.isScrollEnabled, "\(size)")
            // The buttons may sit below the scroll view, in its bottom inset: count that space too.
            XCTAssertGreaterThanOrEqual(scroll.contentSize.height + scroll.adjustedContentInset.bottom + 1, wanted(view),
                                        "\(size): the sheet's text or buttons are squeezed")
        }
    }


    /// Scrolls the step down, moves on, and checks the next step opens at its top (MAR-105): the position of the step
    /// before must not carry over.
    func testEachStepOfCreatingOpensAtItsTopAtEveryTextSize() async throws {
        for size in DynamicTypeSize.allCases {
            let model = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
            model.choose(AvatarLook(code: "frog")!)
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

    /// Waits until the scroll view has stopped moving: its offset stays the same for half a second. A fixed pause was
    /// too short on a busy Mac, so the reason was measured before its scroll had landed (MAR-186). Stops after three
    /// seconds at most, so a screen that never scrolls still fails.
    private func untilScrollEnds(_ scroll: UIScrollView) async {
        let started = Date()
        var last = scroll.contentOffset.y
        var stillSince = started
        while Date().timeIntervalSince(started) < 3 {
            try? await Task.sleep(nanoseconds: 20_000_000)
            if scroll.contentOffset.y != last {
                last = scroll.contentOffset.y
                stillSince = Date()
            } else if Date().timeIntervalSince(stillSince) >= 0.5 {
                return
            }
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
            model.choose(AvatarLook(code: "frog")!)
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
                await untilScrollEnds(scroll)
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
