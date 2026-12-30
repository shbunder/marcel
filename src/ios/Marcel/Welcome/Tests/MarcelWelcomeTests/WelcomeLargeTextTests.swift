import SwiftUI
import UIKit
import XCTest

@testable import MarcelWelcome

/// Every screen before pairing at every text size (MAR-180): on the smallest iPhone, each button and field can be
/// scrolled into view and tapped, also with the keyboard up.
///
/// The screen is shown for real in a window of that size, and its scroll view says how far it scrolls. Inside a live
/// scroll view SwiftUI gives the test runner no accessibility elements, so where each button lies is read from the
/// still drawing of the same screen (the one the pictures use), laid out at the same width. That the two are laid out
/// alike is checked first: the still drawing is as tall as what the scroll view holds, to within the few points the real
/// link field is taller.
@MainActor
final class WelcomeLargeTextTests: XCTestCase {
    /// The smallest iPhone the app runs on (iOS 18): the iPhone SE, 375 by 667 points.
    static let smallest = CGSize(width: 375, height: 667)
    /// What the keyboard covers on it: 216 points of keys and 44 of suggestions. The test runner cannot show the
    /// keyboard; the room it takes is taken off the bottom of the screen, as the keyboard does.
    static let keyboard: CGFloat = 260

    private var windows: [UIWindow] = []

    override func tearDown() async throws {
        windows.forEach { $0.isHidden = true }
        windows = []
    }

    /// One screen before pairing, and the buttons and fields it must offer.
    private struct Screen {
        var name: String
        var flow: () -> WelcomeFlow
        var buttons: [String]
        /// The link field is on it, so the keyboard can be up.
        var typing = false
    }

    private static let refused = "This link no longer works. Ask for a new one."

    private let screens: [Screen] = [
        Screen(name: "welcome", flow: { WelcomeFlow { _ in } }, buttons: ["Scan the code", "Paste", "Type the link"]),
        Screen(name: "camera", flow: {
            let flow = WelcomeFlow { _ in }
            flow.scan()
            return flow
        }, buttons: ["Back"]),
        Screen(name: "camera, a code refused", flow: {
            let flow = WelcomeFlow { _ in }
            flow.scan()
            flow.problem = refused
            return flow
        }, buttons: ["Back"]),
        Screen(name: "pasted link", flow: {
            let flow = WelcomeFlow { _ in }
            flow.type()
            return flow
        }, buttons: ["Link to your family's Marcel", "Connect", "Back"], typing: true),
        Screen(name: "pasted link refused", flow: {
            let flow = WelcomeFlow { _ in }
            flow.type()
            flow.pasted = "https://marcel.example/pair#a-long-code-that-runs-past-the-end-of-the-field"
            flow.problem = refused
            return flow
        }, buttons: ["Link to your family's Marcel", "Connect", "Back"], typing: true),
    ]

    private func window(_ size: CGSize, _ root: UIViewController) -> UIWindow {
        let window = UIWindow(frame: CGRect(origin: .zero, size: size))
        window.rootViewController = root
        window.makeKeyAndVisible()
        windows.append(window)
        root.view.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        return window
    }

    /// The screen as the member sees it, and its scroll view.
    private func live(_ screen: Screen, _ size: DynamicTypeSize, keyboard: Bool,
                      on phone: CGSize = WelcomeLargeTextTests.smallest) throws -> UIScrollView {
        let host = UIHostingController(rootView: WelcomeView(flow: screen.flow()).dynamicTypeSize(size))
        host.additionalSafeAreaInsets.bottom = keyboard ? Self.keyboard : 0
        let window = window(phone, host)
        func find(_ view: UIView) -> UIScrollView? {
            (view as? UIScrollView) ?? view.subviews.lazy.compactMap(find).first
        }
        return try XCTUnwrap(find(window), "\(screen.name), \(size): the screen cannot scroll")
    }

    /// The still drawing of the same screen, as tall as it wants, from the top of what the scroll view holds: how tall it
    /// is and where each element lies in it.
    private func still(_ screen: Screen, _ size: DynamicTypeSize) -> (height: CGFloat, elements: [VoiceOverTree.Element]) {
        let view = WelcomeView(flow: screen.flow()).environment(\.welcomeStill, true).dynamicTypeSize(size)
        let height = UIHostingController(rootView: view.fixedSize(horizontal: false, vertical: true))
            .sizeThatFits(in: CGSize(width: Self.smallest.width, height: 100_000)).height
        VoiceOverTree.switchOn()
        let host = UIHostingController(rootView: view)
        // The scroll view's own content starts under the status bar; so does this.
        host.safeAreaRegions = []
        let window = window(CGSize(width: Self.smallest.width, height: height), host)
        return (height, VoiceOverTree.elements(in: window))
    }

    func testEveryButtonAndFieldBeforePairingCanBeReachedAndTappedAtEveryTextSize() throws {
        for screen in screens {
            for size in DynamicTypeSize.allCases {
                let (height, elements) = still(screen, size)
                for keyboard in screen.typing ? [false, true] : [false] {
                    let when = "\(screen.name), \(size)\(keyboard ? ", keyboard up" : "")"
                    let scroll = try live(screen, size, keyboard: keyboard)
                    // What the scroll view holds is the whole screen, not squeezed into the room on screen.
                    XCTAssertGreaterThanOrEqual(scroll.contentSize.height, height - 1, "\(when): squeezed")
                    // The real link field is a little taller than its still drawing at the largest sizes, no more.
                    XCTAssertLessThanOrEqual(scroll.contentSize.height, height + 4, "\(when): unlike the still drawing")
                    XCTAssertLessThanOrEqual(scroll.contentSize.width, Self.smallest.width + 0.5, "\(when): too wide")
                    let room = scroll.bounds.height - scroll.adjustedContentInset.top - scroll.adjustedContentInset.bottom
                    if scroll.contentSize.height > room + 0.5 {
                        XCTAssertTrue(scroll.isScrollEnabled, "\(when): longer than the screen and cannot scroll")
                    }
                    for title in screen.buttons {
                        guard let element = elements.first(where: { $0.label == title }) else {
                            XCTFail("\(when): no \"\(title)\"")
                            continue
                        }
                        // Where it lies in what the scroll view holds: scrolled to the end, the end is in view.
                        let frame = element.object.accessibilityFrame
                        XCTAssertGreaterThanOrEqual(frame.minY, -0.5, "\(when): \"\(title)\" above the top")
                        XCTAssertLessThanOrEqual(frame.maxY, min(height, scroll.contentSize.height) + 0.5,
                                                 "\(when): \"\(title)\" below the end, out of reach")
                        XCTAssertLessThanOrEqual(frame.height, room, "\(when): \"\(title)\" taller than the room for it")
                        XCTAssertGreaterThanOrEqual(frame.minX, -0.5, "\(when): \"\(title)\" off the left")
                        XCTAssertLessThanOrEqual(frame.maxX, Self.smallest.width + 0.5, "\(when): \"\(title)\" off the right")
                        XCTAssertGreaterThan(frame.height, 0, "\(when): \"\(title)\" has no size")
                    }
                }
            }
        }
    }

    /// On a tall phone the first choices sit at the bottom, under a thumb, and nothing needs scrolling (MAR-371).
    func testOnATallPhoneTheChoicesSitAtTheBottom() throws {
        let tall = CGSize(width: 402, height: 874)
        let scroll = try live(screens[0], .large, keyboard: false, on: tall)
        let room = scroll.bounds.height - scroll.adjustedContentInset.top - scroll.adjustedContentInset.bottom
        XCTAssertEqual(scroll.contentSize.height, room, accuracy: 1, "the page fills the screen, no more")

        VoiceOverTree.switchOn()
        let host = UIHostingController(rootView: WelcomeView(flow: WelcomeFlow { _ in }).environment(\.welcomeStill, true)
            .dynamicTypeSize(.large))
        host.safeAreaRegions = []
        let elements = VoiceOverTree.elements(in: window(CGSize(width: tall.width, height: room), host))
        func frame(_ label: String) throws -> CGRect {
            try XCTUnwrap(elements.first { $0.label == label }, label).object.accessibilityFrame
        }
        // Its words are in the middle of a button of 44 points, 20 above the bottom.
        XCTAssertEqual(try frame("Type the link").midY, room - 20 - 22, accuracy: 1)
        // The title stays right under the gold, which keeps its height.
        XCTAssertEqual(try frame("Welcome to Marcel").minY, tall.width * 0.9 + 28, accuracy: 2)
    }

    /// Reaching them is not enough: each button does what it says at every size.
    func testEachButtonDoesItsWorkAtEveryTextSize() throws {
        for size in DynamicTypeSize.allCases {
            for (title, step) in [("Scan the code", WelcomeFlow.Step.scan), ("Type the link", .paste)] {
                let flow = WelcomeFlow { _ in }
                let found = VoiceOverTree.elements(of: WelcomeView(flow: flow).environment(\.welcomeStill, true)
                    .dynamicTypeSize(size))
                XCTAssertEqual(found.first { $0.isButton && $0.label == title }?.activate(), true, "\(size): \(title)")
                XCTAssertEqual(flow.step, step, "\(size): \(title)")
            }
            var given: [String] = []
            let flow = WelcomeFlow { given.append($0) }
            flow.type()
            flow.pasted = "https://marcel.example/pair#abc"
            let found = VoiceOverTree.elements(of: WelcomeView(flow: flow).environment(\.welcomeStill, true)
                .dynamicTypeSize(size))
            XCTAssertEqual(found.first { $0.isButton && $0.label == "Connect" }?.activate(), true, "\(size): Connect")
            for _ in 0..<50 where given.isEmpty { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
            XCTAssertEqual(given, ["https://marcel.example/pair#abc"], "\(size): Connect")
            XCTAssertEqual(found.first { $0.isButton && $0.label == "Back" }?.activate(), true, "\(size): Back")
            XCTAssertEqual(flow.step, .choose, "\(size): Back")
        }
    }
}
