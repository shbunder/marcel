import Foundation
import XCTest
@testable import AvatarKit

/// What the approved web prototype (engine v10) answers, recorded once: `Fixtures/prototype.json`. Drawings and
/// movements are kept as checksums of their text, so the file stays small.
struct Prototype: Decodable {
    struct Temper: Decodable { var form: String; var temper: String }
    struct Palette: Decodable { var tint: String; var inks: [String: String] }
    /// Every mood of one look, in each of `poses`: one checksum over eight beats, or one beat if the mood is still.
    struct Frames: Decodable { var code: String; var moods: [String: UInt32] }
    /// Four minutes of movement: one checksum for every ten seconds.
    struct Trace: Decodable { var code: String; var seed: UInt32; var dozes: Bool; var windows: [UInt32] }
    struct Event: Decodable { var at: Int; var does: String; var state: String? }

    var tempers: [Temper]
    var palettes: [Palette]
    var frames: [Frames]
    var traces: [Trace]
    var script: [Event]

    static func load() throws -> Prototype {
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("Fixtures/prototype.json")
        return try JSONDecoder().decode(Prototype.self, from: Data(contentsOf: url))
    }

    /// The poses each mood was recorded in.
    static let poses: [AvatarPose] = [
        AvatarPose(),
        AvatarPose(sink: 1),
        AvatarPose(hop: -1, ear: .both, tail: 1),
        AvatarPose(blinking: true, lookX: -1, lookY: -1),
        AvatarPose(sink: 1, ear: .left, lookX: 1, lookY: 1),
        AvatarPose(sink: 1, hop: -1, ear: .right, tail: 1),
    ]

    /// FNV-1a, 32 bits, over ASCII text.
    static func checksum(_ text: String) -> UInt32 {
        text.utf8.reduce(2_166_136_261) { ($0 ^ UInt32($1)) &* 16_777_619 }
    }
}

/// One look of each animal, in the colours of the bundled giraffe.
let oneOfEach: [AvatarLook] = AvatarSpecies.allCases.map { AvatarLook(code: "\($0.rawValue)-00k8-0jeq")! }

extension PixelCanvas {
    /// The letter at a place: `.` where nothing is drawn, `!` outside the canvas.
    func letter(_ x: Int, _ y: Int) -> String { ink(x, y).map { String(UnicodeScalar($0)) } ?? "!" }

    /// The whole picture as lines of letters, as the prototype writes it.
    var text: String {
        stride(from: 0, to: inks.count, by: Self.size)
            .map { String(decoding: inks[$0..<($0 + Self.size)], as: UTF8.self) }.joined(separator: "\n")
    }
}
