import CoreGraphics
import XCTest

/// A picture that cannot be unpacked is named as such, not counted as "every pixel changed" (MAR-380).
final class SnapshotReadTests: XCTestCase {
    /// A small picture with a colour in every pixel, as every snapshot has a background.
    private func picture() throws -> CGImage {
        try image(filledWith: [40, 90, 200, 255])
    }

    /// A picture that draws nothing, as an unpacking that failed leaves it.
    private func emptyPicture() throws -> CGImage {
        try image(filledWith: [0, 0, 0, 0])
    }

    private func image(filledWith pixel: [UInt8]) throws -> CGImage {
        let width = 8, height = 6
        let bytes = Array((0..<(width * height)).map { _ in pixel }.joined())
        let provider = try XCTUnwrap(CGDataProvider(data: Data(bytes) as CFData))
        return try XCTUnwrap(CGImage(
            width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4,
            space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
            provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent))
    }

    func testADamagedReferenceFileCannotBeRead() throws {
        let png = try Snapshot.png(picture())
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let whole = folder.appendingPathComponent("whole.png"), damaged = folder.appendingPathComponent("damaged.png")
        try png.write(to: whole)
        try png.prefix(png.count / 2).write(to: damaged)

        XCTAssertNotNil(Snapshot.readReference(at: whole))
        XCTAssertNil(Snapshot.decode(png.prefix(png.count / 2)))
        XCTAssertNil(Snapshot.readReference(at: damaged))
    }

    func testAReferenceThatDrawsNothingIsNamedNotCountedAsChanged() throws {
        let result = Snapshot.difference(try emptyPicture(), try picture())
        XCTAssertTrue(result.differs)
        XCTAssertEqual(result.message, "the reference image could not be read")
    }

    func testANewPictureThatDrawsNothingIsNamedNotCountedAsChanged() throws {
        let result = Snapshot.difference(try picture(), try emptyPicture())
        XCTAssertTrue(result.differs)
        XCTAssertEqual(result.message, "this run's image could not be read")
    }

    func testTheSamePictureStillPassesAndOneChangedPixelStillFails() throws {
        XCTAssertFalse(Snapshot.difference(try picture(), try picture()).differs)
        var bytes = [UInt8](repeating: 0, count: 8 * 6 * 4)
        for at in stride(from: 0, to: bytes.count, by: 4) { bytes.replaceSubrange(at..<at + 4, with: [40, 90, 200, 255]) }
        bytes.replaceSubrange(0..<4, with: [60, 90, 200, 255])
        let provider = try XCTUnwrap(CGDataProvider(data: Data(bytes) as CFData))
        let changed = try XCTUnwrap(CGImage(
            width: 8, height: 6, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: 32,
            space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
            provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent))
        XCTAssertEqual(Snapshot.difference(try picture(), changed).message, "1 of 48 pixels changed (allowed: 0)")
    }
}
