import SwiftUI
import XCTest
@testable import AvatarKit

/// The pinned pictures of the fifteen ready-made avatars, standing and hopping, on a light and a dark background, and
/// the stand-in. References live in __Snapshots__; a missing one is written and the test fails so it gets looked at and
/// committed. Re-record all with `AVATARKIT_RECORD=1`, or `make record-AvatarKit`.
final class SnapshotTests: XCTestCase {
    static let snapshots = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        .appendingPathComponent("__Snapshots__")

    /// Each animal, light and dark, standing and hopping: the picture the owner looks at before landing.
    func testEveryAnimalStandingAndHoppingInLightAndDarkMatchesItsPicture() throws {
        for look in oneOfEach {
            for (scheme, name) in [(ColorScheme.light, "light"), (.dark, "dark")] {
                for (pose, moment) in [(AvatarPose(), "standing"), (AvatarPose(hop: -1), "hopping")] {
                    try check(AvatarArtist(look: look).image(pose, in: scheme), name: "\(look.code)-\(name)-\(moment).png")
                }
            }
        }
    }

    func testTheStandInMatchesItsPicture() throws {
        for (scheme, name) in [(ColorScheme.light, "light"), (.dark, "dark")] {
            try check(AvatarArtist(look: .standIn).image(AvatarPose(), in: scheme), name: "stand-in-\(name).png")
        }
    }

    /// The fifteen on one sheet, on each background, for the owner to see at once.
    func testTheFifteenOnOneSheetMatchTheirSheets() throws {
        for (scheme, name, background) in [(ColorScheme.light, "light", 0xFAF5F8), (.dark, "dark", 0x262425)] {
            let rows = AvatarLook.readyMade.map { row in row.map { AvatarArtist(look: $0).image(AvatarPose(), in: scheme) } }
            try check(sheet(rows, background: background), name: "ready-made-15-\(name).png")
        }
    }

    // MARK: - Pictures

    /// Cells of 4 screen pixels per avatar pixel, five to a row, one row per group.
    private func sheet(_ rows: [[CGImage]], background: Int) throws -> CGImage {
        let cell = PixelCanvas.size * 4, columns = rows.map(\.count).max() ?? 0
        let context = try XCTUnwrap(CGContext(data: nil, width: columns * cell, height: rows.count * cell, bitsPerComponent: 8,
                                              bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        let colour = AvatarColour(hex: background)
        context.setFillColor(red: Double(colour.red) / 255, green: Double(colour.green) / 255,
                             blue: Double(colour.blue) / 255, alpha: 1)
        context.fill(CGRect(x: 0, y: 0, width: columns * cell, height: rows.count * cell))
        context.interpolationQuality = .none
        for (row, images) in rows.enumerated() {
            for (column, image) in images.enumerated() {
                let y = (rows.count - 1 - row) * cell
                context.draw(image, in: CGRect(x: column * cell, y: y, width: cell, height: cell))
            }
        }
        return try XCTUnwrap(context.makeImage())
    }

    /// Compares a picture with its reference byte for byte. A missing reference (or a recording run) writes it, and the
    /// test fails once so the new picture is looked at and committed.
    private func check(_ image: CGImage, name: String) throws {
        let record = ProcessInfo.processInfo.environment["AVATARKIT_RECORD"] == "1"
        let url = Self.snapshots.appendingPathComponent(name)
        if record || !FileManager.default.fileExists(atPath: url.path) {
            try writePNG(image, to: url)
            XCTFail("recorded \(name): look at it, then commit it")
            return
        }
        let reference = try XCTUnwrap(loadPNG(url), "could not read \(name)")
        XCTAssertEqual(image.width, reference.width, name)
        XCTAssertEqual(image.height, reference.height, name)
        XCTAssertTrue(rgba(image) == rgba(reference), "\(name) no longer matches its reference")
    }

    /// Straight RGBA8 in sRGB, so images from different sources compare byte for byte.
    private func rgba(_ image: CGImage) -> [UInt8] {
        var bytes = [UInt8](repeating: 0, count: image.width * image.height * 4)
        let context = CGContext(data: &bytes, width: image.width, height: image.height, bitsPerComponent: 8,
                                bytesPerRow: image.width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        context.interpolationQuality = .none
        context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        return bytes
    }

    private func writePNG(_ image: CGImage, to url: URL) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        guard let dest = CGImageDestinationCreateWithURL(url as CFURL, "public.png" as CFString, 1, nil) else {
            throw CocoaError(.fileWriteUnknown)
        }
        CGImageDestinationAddImage(dest, image, nil)
        guard CGImageDestinationFinalize(dest) else { throw CocoaError(.fileWriteUnknown) }
    }

    private func loadPNG(_ url: URL) -> CGImage? {
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
        return CGImageSourceCreateImageAtIndex(source, 0, nil)
    }
}
