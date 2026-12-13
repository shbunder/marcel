import CoreGraphics
import SwiftUI
import XCTest
@testable import AvatarKit

/// The bundled giraffe the owner approved: 42 × 42 frames (the 32 × 32 animal with room to move), a light sheet and a
/// dark one whose outline is lighter (ADR-015).
final class SheetResourceTests: XCTestCase {
    func testTheBundledSheetsAreTheApprovedGiraffe() throws {
        for sheet in [SpriteSheet.giraffe, .giraffeDark] {
            XCTAssertEqual(sheet.name, "giraffe")
            XCTAssertEqual(sheet.frameWidth, 42)
            XCTAssertEqual(sheet.frameHeight, 42)
            XCTAssertEqual(sheet.frameCount, 48)
            for loop in ["idle", "thinking", "working1", "working2", "working3", "reading", "talking", "needs_you",
                         "done", "error"] {
                XCTAssertNotNil(sheet.loops[loop], "a \(loop) loop")
            }
        }
        XCTAssertEqual(SpriteSheet.giraffe.loops, SpriteSheet.giraffeDark.loops, "both play the same way")
        XCTAssertNil(Bundle.module.url(forResource: "giraffe-rose-professional", withExtension: "png"),
                     "the old, cut-off giraffe is gone")
    }

    func testEveryStepLastsAMultipleOf120Milliseconds() {
        for loop in SpriteSheet.giraffe.loops.values {
            XCTAssertTrue(loop.steps.allSatisfy { $0.milliseconds % 120 == 0 })
        }
    }

    /// The old sheet's horns touched the top of every frame and were cut off on screen. No drawn pixel may sit on a
    /// frame's outer edge, in either sheet.
    func testNoFrameDrawsOnItsOuterEdge() throws {
        for (name, sheet) in [("light", SpriteSheet.giraffe), ("dark", .giraffeDark)] {
            for index in 0..<sheet.frameCount {
                let alpha = try Self.alpha(sheet.image(frame: index))
                let w = sheet.frameWidth, h = sheet.frameHeight
                let edge = (0..<w).flatMap { [($0, 0), ($0, h - 1)] } + (0..<h).flatMap { [(0, $0), (w - 1, $0)] }
                let drawn = edge.filter { alpha[$0.1 * w + $0.0] > 0 }
                XCTAssertTrue(drawn.isEmpty, "\(name) frame \(index) draws on its edge at \(drawn.prefix(3))")
            }
        }
    }

    func testDarkModeDrawsTheDarkSheetAndAnyOtherSheetIsLeftAlone() throws {
        XCTAssertTrue(SpriteSheet.giraffe.drawn(in: .dark) === SpriteSheet.giraffeDark)
        XCTAssertTrue(SpriteSheet.giraffe.drawn(in: .light) === SpriteSheet.giraffe)
        let fixtures = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appending(path: "Fixtures")
        let fox = try SpriteSheet(json: try Data(contentsOf: fixtures.appending(path: "fox-tangerine-cheerful.json")),
                                  png: try Data(contentsOf: fixtures.appending(path: "fox-tangerine-cheerful.png")))
        XCTAssertTrue(fox.drawn(in: .dark) === fox)
    }

    func testANinetySixPointBoxDrawsTheGiraffe84PointsWide() {
        // 96 pt on a 3× screen is 288 px; 288 / 42 rounds down to 6×, so 252 px, 84 pt.
        let zoom = AvatarSize.zoom(box: 96, frameWidth: 42, frameHeight: 42, displayScale: 3)
        XCTAssertEqual(CGFloat(42 * zoom) / 3, 84)
    }

    /// Each pixel's alpha, row by row.
    static func alpha(_ image: CGImage) throws -> [UInt8] {
        let w = image.width, h = image.height
        var pixels = [UInt8](repeating: 0, count: w * h * 4)
        let context = try XCTUnwrap(CGContext(
            data: &pixels, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
            space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        context.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
        return stride(from: 3, to: pixels.count, by: 4).map { pixels[$0] }
    }
}
