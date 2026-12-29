import Foundation
import XCTest

@testable import MarcelWelcome

/// Welcome shows one thing at a time: two buttons, then the camera or the paste field.
@MainActor
final class WelcomeFlowTests: XCTestCase {
    private struct Refused: LocalizedError {
        var errorDescription: String? { "This link no longer works. Ask for a new one." }
    }

    /// A pairing that records what it was given and fails when told to.
    @MainActor private final class Pairing {
        var given: [String] = []
        var fails = false

        func pair(_ text: String) async throws {
            given.append(text)
            if fails { throw Refused() }
        }
    }

    func testItStartsWithTheTwoChoicesAndGoesToEachAndBack() {
        let flow = WelcomeFlow { _ in }
        XCTAssertEqual(flow.step, .choose)

        flow.scan()
        XCTAssertEqual(flow.step, .scan)
        flow.back()
        XCTAssertEqual(flow.step, .choose)

        flow.type()
        XCTAssertEqual(flow.step, .paste)
        XCTAssertNil(flow.problem)
        flow.back()
        XCTAssertEqual(flow.step, .choose)
    }

    // MARK: The camera hands on each code once, and again after a failure (MAR-205)

    func testTheSameCodeWorksAtASecondScanAfterAFailure() async {
        let pairing = Pairing()
        pairing.fails = true
        let flow = WelcomeFlow(pair: pairing.pair)
        var gate = ScanGate()
        let code = "https://marcel.example/pair#abc"
        var now = Date(timeIntervalSince1970: 0)
        func read() async {
            if gate.lets(code, at: now) {
                await flow.scanned(code)
                gate.tried(at: now)
            }
        }

        // The camera reads the code ten times a second while it is held in front of it.
        for _ in 0..<10 {
            await read()
            now += 0.1
        }
        XCTAssertEqual(pairing.given, [code], "tried once while held still")
        XCTAssertNotNil(flow.problem)

        // Taken away for a moment, then scanned a second time: tried again.
        now += 1
        pairing.fails = false
        await read()
        XCTAssertEqual(pairing.given, [code, code])
        XCTAssertNil(flow.problem)
    }

    func testNothingElseIsHandedOnWhileACodeIsTried() {
        var gate = ScanGate()
        let now = Date(timeIntervalSince1970: 0)

        XCTAssertTrue(gate.lets("one", at: now))
        XCTAssertFalse(gate.lets("two", at: now + 5), "one at a time")
        gate.tried(at: now + 5)
        XCTAssertTrue(gate.lets("two", at: now + 5), "another code at once")
    }

    func testThePasteFieldStillTakesALinkTypedIn() {
        let flow = WelcomeFlow { _ in }
        flow.type()
        flow.pasted = "https://marcel.example/pair#abc"
        XCTAssertEqual(flow.buttonTitle, "Connect")
        XCTAssertTrue(flow.canConnect)
    }

    func testThePasteButtonConnectsAtOnceWithWhatItPasted() async {
        let pairing = Pairing()
        let flow = WelcomeFlow(pair: pairing.pair)
        await flow.paste(["  https://marcel.example/pair#abc\n"])
        XCTAssertEqual(pairing.given, ["https://marcel.example/pair#abc"], "one tap pairs, with no second tap")
        XCTAssertNil(flow.problem)
        XCTAssertFalse(flow.working)
    }

    func testPasteWithNothingPastedSendsNothingAndAsksForTheLink() async {
        let pairing = Pairing()
        let flow = WelcomeFlow(pair: pairing.pair)
        await flow.paste(["   "])
        await flow.paste([])
        XCTAssertEqual(pairing.given, [], "nothing to pair with")
        XCTAssertEqual(flow.step, .paste, "the field is there to type the link in")
        XCTAssertEqual(flow.problem, "Nothing is copied. Copy the link you were sent, then tap Paste.")
    }

    func testARefusedPastedLinkShowsWhyAndKeepsTheLinkInTheField() async {
        let pairing = Pairing()
        pairing.fails = true
        let flow = WelcomeFlow(pair: pairing.pair)
        await flow.paste(["https://marcel.example/pair#old"])
        XCTAssertEqual(flow.step, .paste)
        XCTAssertEqual(flow.problem, "This link no longer works. Ask for a new one.")
        XCTAssertEqual(flow.pasted, "https://marcel.example/pair#old", "kept, to fix or try again")
    }

    func testPastedTextThatIsNoLinkIsNeverShown() async {
        let pairing = Pairing()
        pairing.fails = true
        let flow = WelcomeFlow(pair: pairing.pair)
        for copied in ["my secret password", "https://shop.example/basket#1", "marcel.example/pair#abc"] {
            await flow.paste([copied])
            XCTAssertEqual(flow.step, .paste)
            XCTAssertEqual(flow.problem, "This link no longer works. Ask for a new one.", "the reason pairing gave")
            XCTAssertEqual(flow.pasted, "", "\(copied) is not a pairing link, so it is not put on screen")
        }
    }

    func testTheLinkInACopiedMessageIsTheOneThatPairs() async {
        let pairing = Pairing()
        let flow = WelcomeFlow(pair: pairing.pair)
        await flow.paste(["Hi! Here is your link:\nhttps://marcel.example/pair#abc Tap it, then open the app."])
        await flow.paste(["Two things were copied", "https://marcel.example/pair#xyz"])
        XCTAssertEqual(pairing.given, ["https://marcel.example/pair#abc", "https://marcel.example/pair#xyz"])
    }

    func testThePasteFieldSaysConnectAndWaitsForALink() {
        let flow = WelcomeFlow { _ in }
        flow.type()
        XCTAssertEqual(flow.buttonTitle, "Connect")
        XCTAssertFalse(flow.canConnect, "nothing pasted yet")
        flow.pasted = "   "
        XCTAssertFalse(flow.canConnect, "only spaces")
        flow.pasted = "https://marcel.example/pair#abc"
        XCTAssertTrue(flow.canConnect)
    }

    func testConnectSendsThePastedLinkTrimmed() async {
        let pairing = Pairing()
        let flow = WelcomeFlow(pair: pairing.pair)
        flow.type()
        flow.pasted = "  https://marcel.example/pair#abc\n"
        await flow.connect()
        XCTAssertEqual(pairing.given, ["https://marcel.example/pair#abc"])
        XCTAssertNil(flow.problem)
        XCTAssertFalse(flow.working)
    }

    func testARefusedLinkShowsTheReasonOnTheSameStepAndKeepsTheLink() async {
        let pairing = Pairing()
        pairing.fails = true
        let flow = WelcomeFlow(pair: pairing.pair)
        flow.type()
        flow.pasted = "https://marcel.example/pair#old"
        await flow.connect()
        XCTAssertEqual(flow.problem, "This link no longer works. Ask for a new one.")
        XCTAssertEqual(flow.step, .paste)
        XCTAssertEqual(flow.pasted, "https://marcel.example/pair#old", "kept, to fix or try again")
        XCTAssertFalse(flow.working)
        XCTAssertTrue(flow.canConnect)
    }

    func testAScannedCodePairsAndARefusalStaysOnTheCamera() async {
        let pairing = Pairing()
        pairing.fails = true
        let flow = WelcomeFlow(pair: pairing.pair)
        flow.scan()
        await flow.scanned("https://marcel.example/pair#xyz")
        XCTAssertEqual(pairing.given, ["https://marcel.example/pair#xyz"])
        XCTAssertEqual(flow.step, .scan)
        XCTAssertEqual(flow.problem, "This link no longer works. Ask for a new one.")
    }

    func testGoingBackOrToTheOtherStepClearsTheProblem() async {
        let pairing = Pairing()
        pairing.fails = true
        let flow = WelcomeFlow(pair: pairing.pair)
        flow.scan()
        await flow.scanned("https://marcel.example/pair#xyz")
        flow.back()
        XCTAssertNil(flow.problem)
        XCTAssertEqual(flow.step, .choose)
    }

    func testNothingIsSentTwiceWhileWorkingNorWhenEmpty() async {
        let pairing = Pairing()
        let flow = WelcomeFlow(pair: pairing.pair)
        flow.type()
        await flow.connect()
        XCTAssertEqual(pairing.given, [], "an empty field sends nothing")

        flow.working = true
        flow.pasted = "https://marcel.example/pair#abc"
        XCTAssertFalse(flow.canConnect)
        XCTAssertEqual(flow.buttonTitle, "Connecting…")
        await flow.connect()
        await flow.scanned("https://marcel.example/pair#abc")
        XCTAssertEqual(pairing.given, [], "one pairing at a time")
    }
}
