import SwiftUI
import XCTest

@testable import MarcelWelcome

/// What VoiceOver reads on the welcome screen (APP-A11Y-1).
@MainActor
final class WelcomeVoiceOverTests: XCTestCase {
    /// The paste step, drawn still: the field is plain text there, with the same name the real field gets.
    /// The real field is a UIKit text field, which this tree does not show; `hands.py screen` shows it named.
    private func pasteStep(_ pasted: String = "") -> [VoiceOverTree.Element] {
        let flow = WelcomeFlow { _ in }
        flow.step = .paste
        flow.pasted = pasted
        return VoiceOverTree.elements(of: WelcomeView(flow: flow).environment(\.welcomeStill, true))
    }

    /// The field is named for what goes in it, not read as its grey example.
    func testThePairingLinkFieldIsNamedForWhatGoesInIt() {
        let expected = [
            "Welcome to Marcel", "Paste the link you were sent.", "Link to your family's Marcel", "Connect", "Back",
        ]
        XCTAssertEqual(pasteStep().map(\.label), expected)
        XCTAssertEqual(pasteStep("https://marcel.example/pair#abc").map(\.label), expected, "with a link in it")
    }

    /// After disconnecting from a server out of reach, the welcome screen says that it was not told (MAR-261).
    func testAServerThatWasNotToldIsSaidUnderTheGreyLine() {
        let flow = WelcomeFlow { _ in }
        flow.step = .paste
        let labels = VoiceOverTree.elements(
            of: WelcomeView(flow: flow, note: WelcomeView.serverNotTold).environment(\.welcomeStill, true)
        ).map(\.label)

        XCTAssertEqual(labels.prefix(3), ["Welcome to Marcel", "Paste the link you were sent.", WelcomeView.serverNotTold])
        XCTAssertTrue(WelcomeView.serverNotTold.contains("could not be told"))
    }
}
