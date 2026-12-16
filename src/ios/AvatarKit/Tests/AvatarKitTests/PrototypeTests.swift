import SwiftUI
import XCTest
@testable import AvatarKit

/// The Swift avatars are the ones the owner approved: the same code draws and moves as it does in the prototype.
final class PrototypeTests: XCTestCase {
    func testACodeHasTheSameTemperament() throws {
        for expected in try Prototype.load().tempers {
            let look = try XCTUnwrap(AvatarLook(code: "duck-\(expected.form)-0000"))
            XCTAssertEqual(look.temperament.name, expected.temper, expected.form)
        }
    }

    func testACodeHasTheSameColours() throws {
        let palettes = try Prototype.load().palettes
        XCTAssertEqual(palettes.count, 66)
        for expected in palettes {
            let palette = AvatarPalette(tint: try XCTUnwrap(Int(expected.tint, radix: 36)))
            for (letter, hex) in expected.inks {
                let ink = try XCTUnwrap(letter.utf8.first)
                XCTAssertEqual(palette.colour(of: ink).hex, hex, "ink \(letter) of tint \(expected.tint)")
            }
        }
    }

    func testEveryAnimalIsDrawnTheSameInEveryMood() throws {
        for expected in try Prototype.load().frames {
            let artist = AvatarArtist(look: try XCTUnwrap(AvatarLook(code: expected.code)))
            XCTAssertEqual(Set(expected.moods.keys), Set(AvatarMood.allCases.map(\.rawValue)))
            for mood in AvatarMood.allCases {
                var drawn = ""
                for beat in 0..<(mood.moves ? 8 : 1) {
                    for var pose in Prototype.poses {
                        pose.mood = mood
                        pose.beat = beat
                        drawn += artist.draw(pose).text + "\n"
                    }
                }
                XCTAssertEqual(Prototype.checksum(drawn), expected.moods[mood.rawValue], "\(expected.code) \(mood)")
            }
        }
    }

    func testEveryTemperamentMovesTheSame() throws {
        let prototype = try Prototype.load()
        for expected in prototype.traces {
            var numbers = SeededNumbers(seed: expected.seed)
            let brain = AvatarBrain(look: try XCTUnwrap(AvatarLook(code: expected.code)), at: 0, dozes: expected.dozes,
                                    random: { numbers.next() })
            var script = prototype.script[...]
            var keys = "", windows: [UInt32] = []
            for time in stride(from: 0, to: 240_000, by: 40) {
                while let event = script.first, event.at <= time {
                    script.removeFirst()
                    try play(event, on: brain, at: time)
                }
                keys += key(brain.pose(at: time)) + "\n"
                if time % 10_000 == 9_960 {
                    windows.append(Prototype.checksum(keys))
                    keys = ""
                }
            }
            XCTAssertEqual(windows, expected.windows, "\(expected.code), dozes: \(expected.dozes)")
        }
    }

    /// The recorded drawings are letters; these are the inks whose colour never varies.
    func testTheFixedColoursAreTheSame() {
        let palette = AvatarPalette(tint: 0)
        XCTAssertEqual("wrRtTyh".utf8.map { palette.colour(of: $0).hex },
                       ["#ffffff", "#a8324e", "#ff8fa6", "#a5e4ff", "#4aa8e8", "#ffd83d", "#ff4d6d"])
    }

    /// The giraffe in the app was drawn by the prototype from this code. Every one of its frames, light and dark, is a
    /// picture the Swift giraffe makes, pixel for pixel.
    func testTheGiraffeIsTheOneInTheApp() throws {
        let giraffe = AvatarArtist(look: try XCTUnwrap(AvatarLook(code: "giraffe-00k8-0jeq")))
        var poses: [AvatarPose] = []
        for mood in [AvatarMood.neutral, .happy, .thinking, .working, .talking, .surprised, .waiting, .excited, .worried] {
            for beat in 0..<(mood.moves ? 8 : 1) { for sink in [0, 1] { for hop in [0, -1] { for blinking in [false, true] {
                for lookX in [-1, 0, 1] {
                    poses.append(AvatarPose(mood: mood, beat: beat, sink: sink, hop: hop, blinking: blinking,
                                            lookX: lookX, lookY: mood == .thinking ? -1 : 0))
                }
            } } } }
        }
        for (scheme, sheet) in [(ColorScheme.light, SpriteSheet.giraffe), (.dark, .giraffeDark)] {
            let drawn = Set(poses.map { pixels(giraffe.image($0, in: scheme)) })
            let missing = (0..<sheet.frameCount).filter { !drawn.contains(pixels(sheet.image(frame: $0))) }
            XCTAssertEqual(missing, [], "\(scheme)")
        }
    }

    private func play(_ event: Prototype.Event, on brain: AvatarBrain, at time: Int) throws {
        switch event.does {
        case "poke": brain.poke(at: time)
        default:
            let states: [String: AvatarState] = [
                "idle": .idle, "thinking": .thinking, "working": .working(1), "talking": .talking,
                "needs_you": .needsYou, "done": .done, "error": .error,
            ]
            brain.set(try XCTUnwrap(states[event.state!]), at: time)
        }
    }

    /// The prototype's name for a picture: it changes only when the picture does.
    private func key(_ pose: AvatarPose) -> String {
        let ear = switch pose.ear { case .none: ""; case .left: "L"; case .right: "R"; case .both: "both" }
        return [pose.mood.rawValue, pose.mood.moves ? "\(pose.beat)" : "", "\(pose.sink)", "\(pose.hop)",
                pose.blinking ? "1" : "0", "\(pose.lookX)", "\(pose.lookY)", ear, "\(pose.tail)"].joined(separator: "|")
    }
}

/// Straight RGBA8 in sRGB, so images from different sources compare byte for byte.
func pixels(_ image: CGImage) -> [UInt8] {
    var bytes = [UInt8](repeating: 0, count: image.width * image.height * 4)
    let context = CGContext(data: &bytes, width: image.width, height: image.height, bitsPerComponent: 8,
                            bytesPerRow: image.width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
    return bytes
}
