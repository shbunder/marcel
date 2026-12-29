import SwiftUI
import UIKit
import XCTest

@testable import MarcelWelcome

/// The welcome and lock screens on a phone set to Dutch (MAR-250): no English left on them, and everything fits at the
/// largest text. Run by `make test-dutch` (the runner set to Dutch); in English they skip.
@MainActor
final class InDutchTests: XCTestCase {
    override func setUp() async throws {
        try XCTSkipUnless(Locale.preferredLanguages.first?.hasPrefix("nl") == true, "runs on a phone set to Dutch")
    }

    // MARK: The screens

    private func welcome(_ step: (WelcomeFlow) -> Void, problem: String? = nil) -> WelcomeView {
        let flow = WelcomeFlow { _ in }
        step(flow)
        flow.problem = problem
        return WelcomeView(flow: flow)
    }

    /// Every screen, the lock with its problem showing (Face ID said no).
    private func screens() async -> [(name: String, view: AnyView)] {
        let lock = AppLock(authenticator: Refusing(), now: { 0 }, defaults: UserDefaults(suiteName: UUID().uuidString)!)
        await lock.unlock()
        let nothingCopied = WelcomeFlow { _ in }
        await nothingCopied.paste([])
        return [
            ("nothing copied", AnyView(WelcomeView(flow: nothingCopied))),
            ("after disconnecting", AnyView(WelcomeView(flow: WelcomeFlow { _ in }, note: WelcomeView.serverNotTold))),
            ("the choices", AnyView(welcome { _ in })),
            ("the camera", AnyView(welcome { $0.scan() })),
            ("the link", AnyView(welcome { $0.type() })),
            ("the link, connecting", AnyView(welcome { $0.type(); $0.pasted = "https://marcel.example/pair#abc"; $0.working = true })),
            ("the lock", AnyView(LockView(lock: lock))),
        ]
    }

    // MARK: No English

    func testTheWelcomeStepsSpeakDutch() {
        let flow = WelcomeFlow { _ in }
        flow.type()
        let labels = VoiceOverTree.elements(of: WelcomeView(flow: flow).environment(\.welcomeStill, true)).map(\.label)
        XCTAssertEqual(labels, ["Welkom bij Marcel", "Plak de link die je kreeg.", "Link naar de Marcel van je gezin",
                                "Verbinden", "Terug"])
    }

    func testNoScreenShowsEnglish() async {
        let english = EnglishTexts.load()
        XCTAssertGreaterThan(english.count, 10, "the catalogs were not read")
        for (name, view) in await screens() {
            let elements = VoiceOverTree.elements(of: view.environment(\.welcomeStill, true))
            XCTAssertFalse(elements.isEmpty, name)
            for element in elements {
                for said in [element.label, element.value, element.hint] where !said.isEmpty {
                    XCTAssertNil(english.match(said), "\(name): \"\(said)\" is English")
                }
            }
        }
    }

    func testTheFaceIDReasonIsDutch() async {
        let face = Refusing()
        let lock = AppLock(authenticator: face, now: { 0 }, defaults: UserDefaults(suiteName: UUID().uuidString)!)
        await lock.unlock()
        XCTAssertEqual(face.reason, "Marcel openen")
        XCTAssertEqual(lock.problem, "Niet ontgrendeld. Probeer opnieuw.")
    }

    // MARK: Fits at the largest text

    /// Each screen in a phone-sized window at the largest text: what does not fit scrolls, nothing is squeezed, and no
    /// element reaches past the screen's sides.
    func testEveryScreenFitsAtTheLargestText() async throws {
        for (name, view) in await screens() {
            let sized = view.dynamicTypeSize(.accessibility5)
            let host = UIHostingController(rootView: sized)
            let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 844))
            window.rootViewController = host
            window.makeKeyAndVisible()
            defer { window.isHidden = true }
            host.view.layoutIfNeeded()
            try await Task.sleep(for: .milliseconds(300))
            let wanted = UIHostingController(rootView: sized)
                .sizeThatFits(in: CGSize(width: 390, height: CGFloat.greatestFiniteMagnitude))
            XCTAssertLessThanOrEqual(wanted.width, 390 + 1, "\(name): wider than the phone")
            if let scroll = Self.scrollView(in: host.view) {
                XCTAssertGreaterThanOrEqual(scroll.contentSize.height + 1, wanted.height, "\(name): squeezed")
            } else {
                XCTAssertLessThanOrEqual(wanted.height, 844, "\(name): taller than the phone and cannot scroll")
            }
            for element in VoiceOverTree.elements(of: sized) {
                let frame = element.object.accessibilityFrame
                XCTAssertGreaterThanOrEqual(frame.minX, -1, "\(name): \"\(element.label)\" is cut off at the left")
                XCTAssertLessThanOrEqual(frame.maxX, 391, "\(name): \"\(element.label)\" is cut off at the right")
            }
        }
    }

    private static func scrollView(in view: UIView) -> UIScrollView? {
        (view as? UIScrollView) ?? view.subviews.lazy.compactMap(scrollView).first
    }
}

/// Face ID that says no, and keeps the reason the app gave for asking.
private final class Refusing: Authenticator, @unchecked Sendable {
    var reason = ""
    func canAuthenticate() -> Bool { true }
    func authenticate(reason: String) async -> Bool {
        self.reason = reason
        return false
    }
}

/// The English texts of the catalogs this screen draws from (MarcelWelcome's and PixelKit's), each whose Dutch differs,
/// as a pattern where a value (%@, %lld) may be anything.
struct EnglishTexts {
    var patterns: [(english: String, pattern: NSRegularExpression)]
    var count: Int { patterns.count }

    static func load() -> EnglishTexts {
        let tests = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let welcome = tests.appendingPathComponent("../../Sources/MarcelWelcome/Localizable.xcstrings")
        let pixel = tests.appendingPathComponent("../../../../PixelKit/Sources/PixelKit/Localizable.xcstrings")
        var patterns: [(String, NSRegularExpression)] = []
        for catalog in [welcome, pixel] {
            guard let data = try? Data(contentsOf: catalog.standardizedFileURL),
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let strings = json["strings"] as? [String: [String: Any]] else { continue }
            for (key, entry) in strings where entry["shouldTranslate"] as? Bool != false {
                let dutch = ((entry["localizations"] as? [String: Any])?["nl"] as? [String: Any])
                    .flatMap { ($0["stringUnit"] as? [String: Any])?["value"] as? String }
                guard dutch != key else { continue }
                let escaped = NSRegularExpression.escapedPattern(for: key)
                    .replacingOccurrences(of: "%@", with: ".*").replacingOccurrences(of: "%lld", with: ".*")
                if let pattern = try? NSRegularExpression(pattern: "^\(escaped)$") { patterns.append((key, pattern)) }
            }
        }
        return EnglishTexts(patterns: patterns)
    }

    /// The English text `said` is, or nil.
    func match(_ said: String) -> String? {
        let range = NSRange(said.startIndex..., in: said)
        return patterns.first { $0.pattern.firstMatch(in: said, range: range) != nil }?.english
    }
}
