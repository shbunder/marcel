import SwiftUI
import XCTest
@testable import AvatarKit

@MainActor
final class LivingAvatarTests: XCTestCase {
    private let duck = AvatarLook(code: "duck-0000-0jeq")!
    private let start: TimeInterval = 1_200

    func testAStateChangeShowsOnTheNextBeat() {
        let player = LivingAvatarPlayer(look: duck, state: .idle, dozes: true, at: start)
        let before = player.image(at: start, in: .light)
        player.set(.working(1), at: start + 0.05)
        XCTAssertTrue(player.image(at: start + 0.11, in: .light) === before, "the same picture is not drawn again")
        let after = pixels(player.image(at: start + 0.13, in: .light))
        let working = (0..<8).map { pixels(AvatarArtist(look: duck).image(AvatarPose(mood: .working, beat: $0), in: .light)) }
        XCTAssertTrue(working.contains(after))
    }

    func testATapGetsAReaction() {
        let player = LivingAvatarPlayer(look: duck, state: .idle, dozes: true, at: start)
        let before = pixels(player.image(at: start, in: .light))
        player.poke(at: start)
        XCTAssertNotEqual(pixels(player.image(at: start + 0.12, in: .light)), before)
    }

    func testItFallsAsleepOnlyWhenItMay() {
        for dozes in [true, false] {
            let brain = AvatarBrain(look: duck, at: 0, dozes: dozes, random: { 0.5 })
            let moods = Set(stride(from: 0, to: 120_000, by: 120).map { brain.pose(at: $0).mood })
            XCTAssertEqual(moods.contains(.drowsy), dozes)
            XCTAssertEqual(moods.contains(.sleepy), dozes)
        }
    }

    /// With Reduce Motion nothing ticks: the face must follow the state by itself, and stand still.
    func testReduceMotionShowsEachStatesFace() throws {
        let player = LivingAvatarPlayer(look: duck, state: .idle, dozes: true, at: start)
        let faces: [(AvatarState, AvatarMood)] = [
            (.idle, duck.temperament.rest), (.thinking, .thinking), (.working(2), .working), (.reading, .working),
            (.talking, .talking), (.needsYou, .waiting), (.done, .happy), (.error, .worried),
        ]
        for (state, mood) in faces {
            let expected = pixels(AvatarArtist(look: duck).image(AvatarPose(mood: mood), in: .dark))
            XCTAssertTrue(pixels(player.still(state, in: .dark)) == expected, "\(state)")
        }
    }

    func testReadingLooksLikeWork() {
        XCTAssertEqual(AvatarBrain(look: duck, state: .reading, at: 0).pose(at: 0).mood, .working)
    }

    func testDarkModeDrawsTheDarkPicture() {
        let player = LivingAvatarPlayer(look: duck, state: .idle, dozes: true, at: start)
        let light = pixels(player.still(.idle, in: .light)), dark = pixels(player.still(.idle, in: .dark))
        XCTAssertNotEqual(light, dark)
    }

    /// On screen the whole canvas fits its box, every avatar pixel a crisp square of whole screen pixels.
    func testTheViewShowsTheWholePictureCrisply() throws {
        for box in [CGFloat(24), 48, 96, 120] {
            let view = LivingAvatarView(look: duck, state: .working(1), box: box)
            let renderer = ImageRenderer(content: view.environment(\.displayScale, 3))
            renderer.scale = 3
            renderer.isOpaque = false
            let shown = try XCTUnwrap(renderer.cgImage), side = Int(box) * 3, zoom = side / 42, edge = (side - 42 * zoom) / 2
            XCTAssertEqual(shown.width, side)
            let screen = pixels(shown)
            let matches = (0..<8).contains { beat in
                let picture = pixels(AvatarArtist(look: duck).image(AvatarPose(mood: .working, beat: beat), in: .light))
                return agree(screen, picture, side: side, zoom: zoom, edge: edge)
                    || agree(screen, pixels(AvatarArtist(look: duck).image(
                        AvatarPose(mood: .working, beat: beat, sink: 1), in: .light)), side: side, zoom: zoom, edge: edge)
            }
            XCTAssertTrue(matches, "\(box) pt")
        }
    }

    private func agree(_ screen: [UInt8], _ picture: [UInt8], side: Int, zoom: Int, edge: Int) -> Bool {
        for y in 0..<side {
            for x in 0..<side {
                let column = (x - edge).floorDiv(zoom), row = (y - edge).floorDiv(zoom)
                let inside = (0..<42).contains(column) && (0..<42).contains(row)
                for channel in 0..<4 {
                    let want = inside ? Int(picture[(row * 42 + column) * 4 + channel]) : 0
                    if abs(Int(screen[(y * side + x) * 4 + channel]) - want) > 2 { return false }
                }
            }
        }
        return true
    }
}
