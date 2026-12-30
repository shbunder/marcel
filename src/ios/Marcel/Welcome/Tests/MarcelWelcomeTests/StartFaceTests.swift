import PixelKit
import SwiftUI
import XCTest

@testable import MarcelWelcome

/// The logo's eyes on the start page (MAR-371): how they are drawn, where they look, and what they do by themselves.
@MainActor
final class StartFaceTests: XCTestCase {
    private typealias Block = LogoEyes.Block

    // MARK: Drawn

    /// The logo: each eye 2 wide and 4 high, 2 between them, a white pixel at the top right of each.
    func testOpenEyesAreTheLogos() {
        XCTAssertEqual(LogoEyes().blocks, [
            Block(-3, -2, 2, 4), Block(-2, -2, 1, 1, glint: true),
            Block(1, -2, 2, 4), Block(2, -2, 1, 1, glint: true),
        ])
    }

    /// Shutting, an eye gets lower and keeps its foot; shut, it is a line. The white is gone.
    func testABlinkClosesFromTheTop() {
        XCTAssertEqual(LogoEyes(lids: .half).blocks, [Block(-3, 0, 2, 2), Block(1, 0, 2, 2)])
        XCTAssertEqual(LogoEyes(lids: .shut).blocks, [Block(-3, 1, 2, 0.5), Block(1, 1, 2, 0.5)])
    }

    /// Smiling eyes are two small arches: the same left and right, higher in the middle.
    func testASmileIsTwoArches() {
        let left = LogoEyes(lids: .smile).blocks.filter { $0.x < 0 }
        XCTAssertEqual(left, [Block(-2.5, -0.5, 1, 0.5), Block(-3, 0, 0.5, 1), Block(-1.5, 0, 0.5, 1)])
        XCTAssertEqual(LogoEyes(lids: .smile).blocks.filter { $0.x > 0 },
                       left.map { Block($0.x + 4, $0.y, $0.width, $0.height) })
    }

    /// The white goes to the side the eyes look at.
    func testTheWhiteFollowsTheGaze() {
        func whites(_ x: Double, _ y: Double) -> [Block] { LogoEyes(x: x, y: y).blocks.filter(\.glint) }
        XCTAssertEqual(whites(-1, 0), [Block(-4, -2, 1, 1, glint: true), Block(0, -2, 1, 1, glint: true)])
        XCTAssertEqual(whites(1, 0), [Block(-1, -2, 1, 1, glint: true), Block(3, -2, 1, 1, glint: true)])
        XCTAssertEqual(whites(0, 1.5), [Block(-2, 2.5, 1, 1, glint: true), Block(2, 2.5, 1, 1, glint: true)])
        XCTAssertEqual(whites(0, 1), [Block(-2, -1, 1, 1, glint: true), Block(2, -1, 1, 1, glint: true)], "only a little down")
    }

    // MARK: Looking

    /// Anywhere on the screen: on half pixels, to the finger's side, and never out of the gold.
    func testAGazeLandsOnHalfPixelsInsideTheGold() {
        for rows in [5.4, 7.4, 10.8] {
            let face = StartEyes()
            face.rows = rows
            for x in stride(from: -400.0, through: 400, by: 37) {
                for y in stride(from: -400.0, through: 700, by: 41) {
                    face.look(at: CGPoint(x: x, y: y), width: 390)
                    let eyes = face.eyes
                    XCTAssertEqual((eyes.x * 2).rounded(), eyes.x * 2)
                    XCTAssertEqual((eyes.y * 2).rounded(), eyes.y * 2)
                    XCTAssertGreaterThanOrEqual(eyes.x * x, 0, "to the other side")
                    XCTAssertGreaterThanOrEqual(eyes.y * y, 0, "the other way")
                    for block in eyes.blocks {
                        XCTAssertGreaterThanOrEqual(block.x, -5.5)
                        XCTAssertLessThanOrEqual(block.x + block.width, 5.5)
                        XCTAssertGreaterThanOrEqual(block.y, -rows / 2)
                        XCTAssertLessThanOrEqual(block.y + block.height, rows / 2)
                    }
                }
            }
        }
    }

    func testTheEyesFollowAndThenLookAtYouAgain() {
        let face = StartEyes()
        face.look(at: CGPoint(x: -190, y: 0), width: 390)
        XCTAssertEqual(face.eyes, LogoEyes(x: -2, y: 0))
        face.look(at: CGPoint(x: 0, y: 380), width: 390)
        XCTAssertEqual(face.eyes, LogoEyes(x: 0, y: 2), "a button under the gold")
        face.rest()
        XCTAssertEqual(face.eyes, LogoEyes())
    }

    /// With the camera or the link field open they rest looking down at it.
    func testTheyLookDownAtTheStep() {
        let face = StartEyes()
        face.rows = 7.4
        face.looksDown = true
        XCTAssertEqual(face.eyes, LogoEyes(x: 0, y: 1))
        face.look(at: CGPoint(x: 190, y: 0), width: 390)
        face.rest()
        XCTAssertEqual(face.eyes, LogoEyes(x: 0, y: 1))
        face.looksDown = false
        XCTAssertEqual(face.eyes, LogoEyes())
    }

    // MARK: Living

    /// What the eyes showed during each pause.
    private final class Film {
        var shown: [LogoEyes] = []
    }

    func testABlinkEndsOpen() async {
        let face = StartEyes(), film = Film()
        await face.blink { _ in film.shown.append(face.eyes) }
        XCTAssertEqual(film.shown.map(\.lids), [.half, .shut, .half])
        XCTAssertEqual(face.eyes, LogoEyes())
    }

    func testATapMakesThemSmileAndLookAtYou() async {
        let face = StartEyes(), film = Film()
        face.look(at: CGPoint(x: -190, y: 0), width: 390)
        await face.smile { _ in film.shown.append(face.eyes) }
        XCTAssertEqual(film.shown, [LogoEyes(lids: .smile)])
        XCTAssertEqual(face.eyes, LogoEyes())
    }

    /// A finger during a smile does not break it off.
    func testASmileIsNotBrokenOff() async {
        let face = StartEyes(), film = Film()
        await face.smile { _ in
            face.look(at: CGPoint(x: 190, y: 0), width: 390)
            await face.blink { _ in XCTFail("blinked while smiling") }
            film.shown.append(face.eyes)
        }
        XCTAssertEqual(film.shown, [LogoEyes(lids: .smile)])
    }

    /// Left alone they blink, and now and then glance aside and back; no glance while a finger is on the screen.
    func testLeftAloneTheyBlinkAndGlance() async {
        func film(touched: Bool, chance: Double) async -> [LogoEyes] {
            let face = StartEyes(), film = Film()
            if touched { face.look(at: CGPoint(x: 190, y: 0), width: 390) }
            await face.live(chance: { chance }) { _ in
                film.shown.append(face.eyes)
                if film.shown.count == 5 { throw CancellationError() }
            }
            return film.shown
        }
        let blinks = await film(touched: false, chance: 0.9)
        XCTAssertEqual(blinks.map(\.lids), [.open, .half, .shut, .half, .open])
        let glances = await film(touched: false, chance: 0.1)
        XCTAssertEqual(glances[0], LogoEyes())
        XCTAssertNotEqual(glances[1].x, 0)
        XCTAssertEqual(glances[2], LogoEyes(), "it looks at you again")
        let touched = await film(touched: true, chance: 0.1)
        XCTAssertEqual(touched.map(\.lids), [.open, .half, .shut, .half, .open])
        XCTAssertEqual(Set(touched.map(\.x)), [2])
    }

    /// What happens during a blink is not lost: the finger lifted, another step opened, the gold tapped.
    func testABlinkMissesNothing() async {
        func blinking(_ meanwhile: @escaping (StartEyes) -> Void) async -> StartEyes {
            let face = StartEyes()
            face.look(at: CGPoint(x: -190, y: 0), width: 390)
            await face.blink { _ in if face.eyes.lids == .shut { meanwhile(face) } }
            return face
        }
        let lifted = await blinking { $0.rest() }
        XCTAssertEqual(lifted.eyes, LogoEyes())
        let stepped = await blinking { $0.looksDown = true }
        XCTAssertEqual(stepped.eyes, LogoEyes(x: 0, y: 1.5))
        let followed = await blinking { $0.look(at: CGPoint(x: 190, y: 0), width: 390) }
        XCTAssertEqual(followed.eyes, LogoEyes(x: 2, y: 0))
    }

    /// A tap during a blink makes them smile at once, and the blink does not end the smile.
    func testATapDuringABlinkMakesThemSmile() async {
        let face = StartEyes(), film = Film()
        var smile: Task<Void, Never>?
        await face.blink { _ in
            guard face.eyes.lids == .half, smile == nil else { return }
            smile = Task { await face.smile { _ in for _ in 0..<5 { film.shown.append(face.eyes); await Task.yield() } } }
            await Task.yield()
        }
        await smile?.value
        XCTAssertEqual(film.shown, Array(repeating: LogoEyes(lids: .smile), count: 5))
        XCTAssertEqual(face.eyes, LogoEyes())
    }

    /// The gold gets lower after the eyes look down: they stay inside it, whichever is told first.
    func testTheyLookLessFarDownWhenTheGoldGetsLower() {
        let face = StartEyes()
        face.looksDown = true
        XCTAssertEqual(face.eyes, LogoEyes(x: 0, y: 1.5))
        face.rows = 7.4
        XCTAssertEqual(face.eyes, LogoEyes(x: 0, y: 1))
    }

    /// Stopped halfway a blink (the page went away), the eyes are open.
    func testStoppedHalfwayTheyAreOpen() async {
        let face = StartEyes()
        await face.blink { _ in throw CancellationError() }
        XCTAssertEqual(face.eyes, LogoEyes())
    }

    // MARK: On the page

    /// Whether the page's eyes move by themselves: not with Reduce Motion, and not in a picture.
    func testNothingMovesByItselfWithReduceMotion() {
        XCTAssertTrue(StartEyes.movesByItself(reduceMotion: false, still: false))
        XCTAssertFalse(StartEyes.movesByItself(reduceMotion: true, still: false))
        XCTAssertFalse(StartEyes.movesByItself(reduceMotion: false, still: true))
    }

    /// The page itself: its eyes live, but with Reduce Motion they do nothing by themselves; opening a step makes them look
    /// down at it, and "Back" up again.
    func testThePageGivesItsEyesTheirLife() async throws {
        /// Waits until it is so, at most 20 seconds; says how long it took, or nil.
        func wait(until isSo: () -> Bool) async throws -> Duration? {
            let start = ContinuousClock.now
            while !isSo() {
                if ContinuousClock.now - start > .seconds(20) { return nil }
                try await Task.sleep(for: .milliseconds(10))
            }
            return ContinuousClock.now - start
        }
        var untilABlink = Duration.zero
        for reduceMotion in [false, true] {
            let face = StartEyes(), flow = WelcomeFlow { _ in }, film = Film()
            let page = WelcomeView(flow: flow, face: face) { _ in
                film.shown.append(face.eyes)
                try await Task.sleep(for: .milliseconds(5))
            }
            let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 844))
            window.rootViewController = UIHostingController(rootView: page.environment(\._accessibilityReduceMotion, reduceMotion))
            window.makeKeyAndVisible()
            defer { window.isHidden = true }
            if reduceMotion {
                // Three times as long as the blink took without it.
                try await Task.sleep(for: untilABlink * 3 + .milliseconds(500))
                XCTAssertEqual(film.shown, [], "moves by itself with Reduce Motion on")
            } else {
                let took = try await wait { film.shown.contains { $0.lids == .shut } }
                untilABlink = try XCTUnwrap(took, "never blinks by itself")
            }
            flow.type()
            let down = try await wait { face.looksDown }
            XCTAssertNotNil(down, "does not look down at the link field")
            flow.back()
            let up = try await wait { !face.looksDown }
            XCTAssertNotNil(up, "keeps looking down after Back")
        }
    }

    /// The finger watcher says when the finger is gone, also when iOS takes the touch away, and holds nothing back.
    func testTheFingerWatcherLetsGo() {
        for end in [FingerWatcher.Recognizer.touchesEnded, FingerWatcher.Recognizer.touchesCancelled] {
            let watcher = FingerWatcher.Recognizer()
            var told: [CGPoint?] = []
            watcher.moved = { told.append($0) }
            end(watcher)([], UIEvent())
            XCTAssertEqual(told, [nil])
            XCTAssertFalse(watcher.cancelsTouchesInView)
            XCTAssertFalse(watcher.delaysTouchesEnded)
            XCTAssertFalse(watcher.canPrevent(UITapGestureRecognizer()))
            XCTAssertFalse(watcher.canBePrevented(by: UIPanGestureRecognizer()))
        }
    }

    /// The gold is nearly as high as the screen is wide, lower for the camera and the field, lowest with large text.
    func testTheGoldGetsLowerWhenTheStepNeedsRoom() {
        XCTAssertEqual(StartFace.share(.choose, largeText: false), 0.9)
        XCTAssertEqual(StartFace.share(.scan, largeText: false), 0.62)
        XCTAssertEqual(StartFace.share(.paste, largeText: false), 0.62)
        for step in [WelcomeFlow.Step.choose, .scan, .paste] {
            XCTAssertEqual(StartFace.share(step, largeText: true), 0.45)
        }
    }

    /// The gold and the eyes' brown are the app icon's.
    func testTheColoursAreTheIcons() {
        XCTAssertEqual(StartFace.gold, PixelColor(0xEBC141))
        XCTAssertEqual(StartFace.gold, MemberLook.standIn.main)
        XCTAssertGreaterThan(Neutral.shadowGrey.contrast(with: StartFace.gold), 4.5, "the words on the gold button")
        XCTAssertGreaterThan(PixelColor(0xFFFFFF).contrast(with: WelcomePasteButton.tint), 4.5, "the white words of Paste")
    }
}
