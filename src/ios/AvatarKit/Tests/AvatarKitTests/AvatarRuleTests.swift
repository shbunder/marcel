import SwiftUI
import XCTest
@testable import AvatarKit

/// The owner's rules for every avatar (ADR-015 and the board), run over the fifteen ready-made animals.
final class AvatarRuleTests: XCTestCase {
    /// Every combination of the ways a body can move.
    private let bodies: [AvatarPose] = {
        var all: [AvatarPose] = []
        for sink in [0, 1] { for hop in [0, -1] { for ear in AvatarPose.Ear.allCases { for tail in [0, 1] {
            all.append(AvatarPose(sink: sink, hop: hop, ear: ear, tail: tail))
        } } } }
        return all
    }()

    // MARK: Rule 1, nothing is ever cut off

    func testNothingIsEverCutOff() {
        for look in oneOfEach {
            let artist = AvatarArtist(look: look)
            for pose in bodies { XCTAssertEqual(artist.draw(pose).lost, 0, "\(look.code) \(pose)") }
            // a face and its mark move with the head only, so ears and tail need no second look
            for mood in AvatarMood.allCases {
                for beat in 0..<(mood.moves ? 8 : 1) {
                    for (sink, hop) in [(0, 0), (1, 0), (0, -1), (1, -1)] {
                        let pose = AvatarPose(mood: mood, beat: beat, sink: sink, hop: hop)
                        XCTAssertEqual(artist.draw(pose).lost, 0, "\(look.code) \(pose)")
                    }
                }
            }
        }
    }

    func testAPixelOutsideTheCanvasIsCounted() {
        var canvas = PixelCanvas()
        canvas.put(-5, -8, ink("b"))
        canvas.put(36, 33, ink("b"))
        XCTAssertEqual(canvas.lost, 0, "the four corners are inside")
        for (x, y) in [(-6, 0), (37, 0), (0, -9), (0, 34)] { canvas.put(x, y, ink("b")) }
        XCTAssertEqual(canvas.lost, 4)
        // an outline that falls outside counts too
        var edge = PixelCanvas()
        edge.draw(PixelPart(-5, 0, ["b"]))
        XCTAssertEqual(edge.lost, 1)
    }

    // MARK: Rule 2, every movement lands on one 120 ms beat

    func testEveryMovementLandsOnTheBeat() {
        for (index, look) in oneOfEach.enumerated() {
            var numbers = SeededNumbers(seed: UInt32(index))
            let brain = AvatarBrain(look: look, at: 0, random: { numbers.next() })
            let states: [AvatarState] = [.idle, .thinking, .needsYou, .idle, .talking, .done, .working(2), .error, .idle]
            // asked as a screen asks, at uneven moments that are hardly ever a beat
            var last = brain.pose(at: 0), lastTime = 0, changedAt = 0, changes = 0
            for time in stride(from: 17, to: 120_000, by: 17) {
                if time / 13_331 != lastTime / 13_331 { brain.set(states[time / 13_331 % states.count], at: time) }
                if time / 7_013 != lastTime / 7_013 { brain.poke(at: time) }
                let pose = brain.pose(at: time), beat = time / 120
                if pose != last {
                    XCTAssertNotEqual(beat, lastTime / 120, "\(look.code) changed between two beats, at \(time) ms")
                    XCTAssertGreaterThan(beat, changedAt, "\(look.code) showed a picture for less than a beat")
                    (last, changedAt, changes) = (pose, beat, changes + 1)
                }
                lastTime = time
            }
            XCTAssertGreaterThan(changes, 100, "\(look.code) hardly moved")
        }
    }

    // MARK: Rule 3, every animal has the icon's eye at rest

    func testEveryAnimalHasTheIconsEyeAtRest() {
        for look in oneOfEach {
            let canvas = AvatarArtist(look: look).draw(AvatarPose())
            for eye in [look.recipe!.animal.face.eyeL, look.recipe!.animal.face.eyeR] {
                let rows = (0..<3).map { y in (0..<2).map { x in canvas.letter(eye.x + x, eye.y + y) }.joined() }
                XCTAssertEqual(rows, ["ow", "oo", "oo"], look.code)
                // two wide and three tall: the pixels around it are not eye
                for (x, y) in [(-1, 1), (2, 1), (0, -1), (1, -1), (0, 3), (1, 3)] {
                    XCTAssertNotEqual(canvas.letter(eye.x + x, eye.y + y), "o", "\(look.code) has a bigger eye")
                }
            }
        }
    }

    /// What may lie under an eye. One surface, and any hair on top of it: an eye may run over the animal's hair, on every
    /// avatar (owner, 2026-12-21, decision a369969c2a40). Nothing, the outline or the shadow never. A heart is drawn
    /// larger on purpose, so it is held only to "nothing".
    func testWhatMayLieUnderAnEye() {
        XCTAssertNil(eyeProblem([("b", false)], heart: false))
        XCTAssertNil(eyeProblem([("b", false), ("e", true)], heart: false), "an eye over hair")
        XCTAssertNil(eyeProblem([("e", true)], heart: false), "an eye wholly on hair")
        XCTAssertNil(eyeProblem([("b", false), ("e", true), ("e", true)], heart: false), "hair of two shades")
        XCTAssertNotNil(eyeProblem([("b", false), ("c", false)], heart: false), "two body colours")
        XCTAssertNotNil(eyeProblem([("b", false), ("e", true), ("c", false)], heart: false), "hair and two body colours")
        XCTAssertNotNil(eyeProblem([("b", false), ("o", false)], heart: false), "the outline")
        XCTAssertNotNil(eyeProblem([("e", true), ("o", true)], heart: false), "the outline on hair")
        XCTAssertNotNil(eyeProblem([("b", false), ("S", false)], heart: false), "the shadow")
        XCTAssertNotNil(eyeProblem([("b", false), (".", false)], heart: false), "nothing")
        XCTAssertNotNil(eyeProblem([("e", true), (".", false)], heart: false), "nothing beside hair")
        XCTAssertNil(eyeProblem([("b", false), ("c", false)], heart: true), "a heart is held to less on purpose")
        XCTAssertNotNil(eyeProblem([("b", false), (".", false)], heart: true), "a heart on nothing")
    }

    func testEveryEyeSitsOnOneSurfaceAndNothingCoversIt() {
        for look in oneOfEach {
            let artist = AvatarArtist(look: look)
            for mood in AvatarMood.allCases {
                // it looks up only while it thinks, where a tap may change its face
                let looksUp = [.thinking, .happy, .laughing, .love, .wink, .excited, .startled].contains(mood)
                for (x, y) in [(0, 0), (-1, 0), (1, 0)] + (looksUp ? [(-1, -1), (1, -1)] : []) {
                    for hop in [0, -1] {
                        let pose = AvatarPose(mood: mood, hop: hop, lookX: x, lookY: y)
                        var under = PixelCanvas()
                        artist.drawBody(pose, on: &under)
                        var eyes = under
                        artist.drawEyes(pose, on: &eyes)
                        var hair = PixelCanvas()
                        artist.drawBody(pose, on: &hair, onlyHair: true)
                        let done = artist.draw(pose)
                        for half in [-5..<16, 16..<37] {
                            var surfaces: [(letter: String, hair: Bool)] = []
                            for py in -8..<34 { for px in half where eyes.letter(px, py) != under.letter(px, py) {
                                // hair counts only where it is the thing on top, not where the body is drawn over it
                                let onHair = hair.ink(px, py) != nil && hair.ink(px, py) == under.ink(px, py)
                                surfaces.append((under.letter(px, py), onHair))
                                XCTAssertEqual(done.letter(px, py), eyes.letter(px, py), "\(look.code) \(pose)")
                            } }
                            if let problem = eyeProblem(surfaces, heart: mood.eyes == .heart) {
                                XCTFail("\(look.code) \(pose): \(problem)")
                            }
                        }
                    }
                }
            }
        }
    }

    /// The rule for one eye, pixel by pixel: what each pixel under it is, and whether that is hair. Returns what is wrong,
    /// or nil. The same rule the reader applies to a recipe (AvatarRecipe.checkRules).
    private func eyeProblem(_ surfaces: [(letter: String, hair: Bool)], heart: Bool) -> String? {
        // hearts are drawn larger than the eye on purpose: on the frog they reach past its white
        if surfaces.contains(where: { $0.letter == "." }) { return "an eye lies on nothing" }
        if !heart, surfaces.contains(where: { $0.letter == "o" || $0.letter == "S" }) {
            return "an eye lies on the outline or the shadow"
        }
        if !heart, Set(surfaces.filter { !$0.hair }.map(\.letter)).count > 1 {
            return "an eye lies on more than one surface"
        }
        return nil
    }

    /// A "!", a heart or "zz" floats clear of the animal, ears up and mid-hop included.
    func testNoFloatingMarkTouchesTheAnimal() {
        for look in oneOfEach {
            let artist = AvatarArtist(look: look)
            for mark in AvatarMark.allCases where mark != .sweat {
                let spot = artist.spot(for: mark)
                for body in bodies {
                    var animal = PixelCanvas()
                    artist.drawBody(body, on: &animal)
                    for beat in 0..<8 {
                        let (rows, dy) = mark.drawing(beat: beat)
                        for (y, row) in rows.enumerated() { for (x, ink) in row.enumerated() where ink != empty {
                            let under = animal.letter(spot.x + x, spot.y + y + dy)
                            XCTAssertTrue([".", "S"].contains(under), "\(look.code): \(mark) touches \(under)")
                        } }
                    }
                }
            }
        }
    }

    // MARK: Rule 4, every avatar moves at least one part (owner, 2026-12-17)

    func testEveryAvatarMovesAtLeastOnePart() {
        for look in oneOfEach {
            XCTAssertTrue(look.recipe!.animal.parts.contains { $0.tag != nil }, "\(look.code) has no moving part")
        }
    }

    // MARK: Colours (ADR-015)

    /// The two colours come from the wheel and its shift: all 72 pairs keep the button text readable.
    func testDarkTextReadsOnEverySecondColourAndEveryAnimalShowsIt() {
        let text = AvatarColour(hex: 0x262425)
        for wheel in stride(from: 0.0, to: 360, by: 15) {
            for shift in [0, -15, 15] {
                let palette = AvatarPalette(wheel: wheel, shift: shift)
                XCTAssertGreaterThanOrEqual(contrast(palette.second, text), 6.75, "wheel \(wheel), shift \(shift)")
            }
        }
        for look in oneOfEach {
            let letters = AvatarArtist(look: look).draw(AvatarPose()).text
            XCTAssertGreaterThanOrEqual(letters.filter { $0 == "a" || $0 == "A" }.count, 10, look.code)
        }
    }

    /// The animal's own main colour shows on the dark background (the reader refuses a recipe that does not). The outline
    /// on a dark background is a separate question for the owner.
    func testTheMainColourShowsOnTheDarkBackground() {
        let background = AvatarColour(hex: 0x262425)
        for look in oneOfEach {
            XCTAssertGreaterThanOrEqual(contrast(look.recipe!.main, background), 3, look.code)
        }
    }
}
