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

    /// Waits until `holds` is true, looking every 20 ms, and says whether it came. A test waits for the state it
    /// checks, not for a time: a fixed pause (MAR-186), and then waiting until the scroll had been still for half a
    /// second (MAR-307), both measured on a busy Mac before the screen had scrolled at all. `within` only ends the wait
    /// for a screen that never gets there, so that one still fails.
    private func until(within seconds: TimeInterval = 20, _ holds: () -> Bool) async -> Bool {
        let deadline = Date().addingTimeInterval(seconds)
        while !holds() {
            if Date() > deadline { return false }
            try? await Task.sleep(nanoseconds: 20_000_000)
        }
        return true
    }

    /// Where the screen reports its parts, in window points: "field", "reason" and "buttons" (MAR-106).
    private final class Layout {
        var boxes: [String: CGRect] = [:]

        /// What is wrong with where the name field and its reason are, in `shown` (the scroll view, in window points):
        /// nothing when both are on the screen above the buttons. What the buttons cover starts at their top.
        func faults(shown: CGRect) -> [String] {
            guard let buttons = boxes["buttons"] else { return ["the buttons were not reported"] }
            return ["field", "reason"].flatMap { part -> [String] in
                guard let box = boxes[part] else { return ["the \(part) was not reported"] }
                var faults: [String] = []
                if box.minY < shown.minY - 1 { faults.append("the \(part) is above the screen (\(box.minY) < \(shown.minY))") }
                if box.maxY > buttons.minY + 1 {
                    faults.append("the \(part) is behind the buttons (\(box.maxY) > \(buttons.minY))")
                }
                return faults
            }
        }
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
                let host = try XCTUnwrap(self.window)
                let shown = scroll.convert(scroll.bounds, to: host)
                // The screen scrolls the reason up by itself (MAR-106); on a busy Mac that can take seconds.
                _ = await until { layout.faults(shown: shown).isEmpty }
                XCTAssertEqual(layout.faults(shown: shown), [], "\(label) \(size)")
            }
        }
    }

    /// The wait above ends when the field is above the buttons, so it must not pass a screen that leaves the field
    /// behind them: here a screen that never scrolls it up (MAR-307).
    func testAFieldLeftBehindTheButtonsStillFails() async throws {
        let layout = Layout()
        let screen = ScrollView {
            VStack(spacing: 16) {
                Color.clear.frame(height: 600)
                Text("field").onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { layout.boxes["field"] = $0 }
                Text("reason").onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { layout.boxes["reason"] = $0 }
            }
        }
        .safeAreaInset(edge: .bottom) {
            Text("Continue").frame(maxWidth: .infinity, minHeight: 60)
                .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { layout.boxes["buttons"] = $0 }
        }
        let scroll = try XCTUnwrap(scrollView(of: screen, height: 540))
        let shown = scroll.convert(scroll.bounds, to: try XCTUnwrap(self.window))
        let came = await until(within: 1) { layout.faults(shown: shown).isEmpty }
        XCTAssertFalse(came)
        XCTAssertTrue(layout.faults(shown: shown).contains { $0.hasPrefix("the field is behind the buttons") },
                      "\(layout.faults(shown: shown))")
    }

    // PROBE MAR-307 (temporary)
    func testProbeMAR307() async throws {
        var lines: [String] = []
        for round in 0..<30 {
            for size in [DynamicTypeSize.accessibility1, .accessibility3] {
                let model = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
                let create = CreateMarcel(model: model)
                await create.next()
                model.name = String(repeating: "a", count: 31)
                let layout = Layout()
                let report: (String, CGRect) -> Void = { layout.boxes[$0] = $1 }
                let screen = CreateMarcelScreen(create: create) {}.dynamicTypeSize(size).environment(\.reportNameLayout, report)
                let start = Date()
                let scroll = try XCTUnwrap(scrollView(of: screen, height: 540))
                let shownAfter = Date().timeIntervalSince(start)
                let offsetAtShown = scroll.contentOffset.y
                func above() -> Bool {
                    guard let f = layout.boxes["field"], let b = layout.boxes["buttons"] else { return false }
                    return f.maxY <= b.minY + 1
                }
                var lastMove = Date(); var last = scroll.contentOffset.y
                var cameAt: Double? = above() ? 0 : nil
                var oldWaitReturnedAt: Double?
                while Date().timeIntervalSince(start) < 15 {
                    try? await Task.sleep(nanoseconds: 20_000_000)
                    if scroll.contentOffset.y != last { last = scroll.contentOffset.y; lastMove = Date() }
                    else if oldWaitReturnedAt == nil, Date().timeIntervalSince(lastMove) >= 0.5 {
                        oldWaitReturnedAt = Date().timeIntervalSince(start)
                        if !above() { lines.append("PROBE OLDWAIT-WOULD-FAIL r\(round) \(size) field=\(layout.boxes["field"]?.maxY ?? -1)") }
                    }
                    if cameAt == nil, above() { cameAt = Date().timeIntervalSince(start) }
                    if cameAt != nil, oldWaitReturnedAt != nil { break }
                }
                lines.append(String(format: "PROBE r%d %@ shown=%.2f offsetAtShown=%.1f cameAt=%@ oldWaitReturned=%@ final=%.1f",
                    round, "\(size)", shownAfter, offsetAtShown, cameAt.map { String(format: "%.2f", $0) } ?? "NEVER",
                    oldWaitReturnedAt.map { String(format: "%.2f", $0) } ?? "-", scroll.contentOffset.y))
            }
        }
        try lines.joined(separator: "\n").write(toFile: NSTemporaryDirectory() + "probe307.txt", atomically: true, encoding: .utf8)
        print(lines.joined(separator: "\n"))
    }
}
