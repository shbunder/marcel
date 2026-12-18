import SwiftUI
import XCTest

@testable import MarcelWelcome

/// What VoiceOver reads on the welcome screen (APP-A11Y-1).
@MainActor
final class WelcomeVoiceOverTests: XCTestCase {
    /// The paste step, drawn still: the field is plain text there, with the same name the real field gets.
    private func pasteStep(_ pasted: String = "") -> [VoiceOverTree.Element] {
        let flow = WelcomeFlow { _ in }
        flow.paste()
        flow.pasted = pasted
        return VoiceOverTree.elements(of: WelcomeView(flow: flow).environment(\.welcomeStill, true))
    }

    /// The field is named for what goes in it, not read as its grey example.
    func testThePairingLinkFieldIsNamedForWhatGoesInIt() {
        XCTAssertEqual(pasteStep().map(\.label), [
            "Welcome to Marcel", "Paste the link you were sent.", "Link to your family's Marcel", "Connect", "Back",
        ])
    }

    /// Empty, the field reads its grey example after its name; once a link is in, the link.
    func testTheFieldReadsWhatIsInItAfterItsName() {
        let empty = pasteStep().first { $0.label == "Link to your family's Marcel" }
        XCTAssertEqual(empty?.value, "https://…/pair#…")
        let pasted = pasteStep("https://marcel.example/pair#abc").first { $0.label == "Link to your family's Marcel" }
        XCTAssertEqual(pasted?.value, "https://marcel.example/pair#abc")
    }
}
