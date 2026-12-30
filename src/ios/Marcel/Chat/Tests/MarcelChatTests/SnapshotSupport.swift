import ImageIO
import SwiftUI
import UniformTypeIdentifiers
import UIKit
import XCTest
@testable import PixelKit
@testable import MarcelChat

/// PixelKit's snapshot rules, for the connection screens (copied: test support cannot be shared between packages).
/// Snapshot testing without a dependency: render a view with `ImageRenderer`, compare it pixel by pixel with the
/// PNG in `__Snapshots__/`, and fail on any visible change. To accept a deliberate change, re-record:
/// `SIMCTL_CHILD_MARCELCHAT_RECORD=1 make -C src/ios test-MarcelChat`, look at the new PNGs, and commit them.
/// A missing reference is recorded and fails the test, so a new snapshot is never silently accepted.
enum Snapshot {
    /// The three looks every component is checked in, and the two text sizes between which rows change their layout.
    enum Variant: String, CaseIterable {
        case light, dark, largestText = "ax5"
        case largestOrdinaryText = "xxxl", firstLargeText = "ax1"
        /// Dark at the largest text size, for a part that must hold both at once (MAR-227).
        case darkLargestText = "dark-ax5"

        static let allCases: [Variant] = [.light, .dark, .largestText]

        var scheme: ColorScheme { self == .dark || self == .darkLargestText ? .dark : .light }
        var dynamicType: DynamicTypeSize { switch self {
        case .light, .dark: .large
        case .largestOrdinaryText: .xxxLarge
        case .firstLargeText: .accessibility1
        case .largestText, .darkLargestText: .accessibility5
        } }
    }

    static let width: CGFloat = 390
    static let scale: CGFloat = 2

    static var referenceFolder: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("__Snapshots__")
    }

    static var failureFolder: URL {
        // src/ios/.build/chat-snapshot-failures (ignored by git)
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent(".build/chat-snapshot-failures")
    }

    static var isRecording: Bool { ProcessInfo.processInfo.environment["MARCELCHAT_RECORD"] == "1" }

    /// Renders `view` the way the snapshot tests see it: on the soft ground, 390 pt wide, Reduce Motion
    /// pinned on so the blinking ▼ is always drawn.
    @MainActor
    static func render<V: View>(_ view: V, variant: Variant, width: CGFloat = width, padding: CGFloat = 16) -> CGImage? {
        let content = view
            .padding(padding)
            .frame(width: width)
            .background(ChatPalette(variant.scheme).well.color)
            .environment(\.colorScheme, variant.scheme)
            .environment(\.dynamicTypeSize, variant.dynamicType)
            .environment(\.pixelReduceMotionOverride, true)
            .environment(\.pixelRendersOffscreen, true)
        let renderer = ImageRenderer(content: content)
        renderer.scale = scale
        renderer.proposedSize = ProposedViewSize(width: width, height: nil)
        return renderer.cgImage
    }

    /// The simulator runtime the references were drawn on (`__Snapshots__/runtime.txt`). Text rendering changes
    /// between iOS versions, so comparing on another runtime would fail for reasons that are not a design change.
    static var runtime: String { UIDevice.current.systemVersion }

    static func checkRuntime(file: StaticString, line: UInt) -> Bool {
        let marker = referenceFolder.appendingPathComponent("runtime.txt")
        if isRecording {
            try? FileManager.default.createDirectory(at: referenceFolder, withIntermediateDirectories: true)
            try? Data((runtime + "\n").utf8).write(to: marker)
            return true
        }
        let recorded = (try? String(contentsOf: marker, encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard let recorded, recorded == runtime else {
            XCTFail("The reference snapshots were drawn on iOS \(recorded ?? "(unknown)"), this simulator runs iOS "
                + "\(runtime). Re-record them with `SIMCTL_CHILD_MARCELCHAT_RECORD=1 make -C src/ios test-MarcelChat` and look at them.", file: file, line: line)
            return false
        }
        return true
    }

    /// Checks `view` in every variant against its reference images.
    @MainActor
    static func assert<V: View>(
        _ view: V, named name: String, variants: [Variant] = Variant.allCases, width: CGFloat = width,
        padding: CGFloat = 16, file: StaticString = #filePath, line: UInt = #line
    ) {
        guard checkRuntime(file: file, line: line) else { return }
        for variant in variants {
            let fileName = "\(name).\(variant.rawValue).png"
            guard let image = render(view, variant: variant, width: width, padding: padding) else {
                XCTFail("\(fileName): the view did not render", file: file, line: line)
                continue
            }
            compare(image, fileName: fileName, file: file, line: line)
        }
    }

    static func compare(_ image: CGImage, fileName: String, file: StaticString, line: UInt) {
        let reference = referenceFolder.appendingPathComponent(fileName)
        let exists = FileManager.default.fileExists(atPath: reference.path)
        if isRecording || !exists {
            do {
                try FileManager.default.createDirectory(at: referenceFolder, withIntermediateDirectories: true)
                try png(image).write(to: reference)
            } catch {
                XCTFail("\(fileName): could not record (\(error))", file: file, line: line)
                return
            }
            if !exists || isRecording {
                XCTFail("\(fileName): recorded a new reference image. Look at it, then run the tests again.",
                        file: file, line: line)
            }
            return
        }
        guard let expected = readReference(at: reference) else {
            XCTFail("\(fileName): the reference image could not be read", file: file, line: line)
            return
        }
        let result = difference(expected, image)
        guard result.differs else { return }
        try? FileManager.default.createDirectory(at: failureFolder, withIntermediateDirectories: true)
        let actualURL = failureFolder.appendingPathComponent(fileName)
        try? png(image).write(to: actualURL)
        XCTFail("\(fileName): \(result.message). This run's image is at \(actualURL.path)", file: file, line: line)
    }

    struct Difference {
        var differs: Bool
        var message: String
    }

    /// A pixel counts as changed when any channel moves by more than 8 of 255, and one changed pixel fails.
    /// Rendering is deterministic for one simulator runtime, so a single changed digit is caught; the per-channel
    /// slack only absorbs rounding. References are tied to that runtime (see README.md).
    static func difference(_ expected: CGImage, _ actual: CGImage) -> Difference {
        guard expected.width == actual.width, expected.height == actual.height else {
            return Difference(differs: true, message: "the size changed from \(expected.width)×\(expected.height) "
                + "to \(actual.width)×\(actual.height) pixels")
        }
        // A picture that could not be unpacked draws nothing; counted as it is, every pixel would have changed
        // (MAR-380). Draw it once more, and otherwise say which picture could not be read.
        guard let a = pixels(expected) ?? pixels(expected) else {
            return Difference(differs: true, message: "the reference image could not be read")
        }
        guard let b = pixels(actual) ?? pixels(actual) else {
            return Difference(differs: true, message: "this run's image could not be read")
        }
        var changed = 0
        var index = 0
        while index < a.count {
            if abs(Int(a[index]) - Int(b[index])) > 8 || abs(Int(a[index + 1]) - Int(b[index + 1])) > 8
                || abs(Int(a[index + 2]) - Int(b[index + 2])) > 8 || abs(Int(a[index + 3]) - Int(b[index + 3])) > 8 {
                changed += 1
            }
            index += 4
        }
        let total = expected.width * expected.height
        let allowed = 0
        return Difference(differs: changed > allowed,
                          message: "\(changed) of \(total) pixels changed (allowed: \(allowed))")
    }

    static func rgba(_ image: CGImage) -> [UInt8] {
        var bytes = [UInt8](repeating: 0, count: image.width * image.height * 4)
        let space = CGColorSpace(name: CGColorSpace.sRGB)!
        bytes.withUnsafeMutableBytes { buffer in
            let context = CGContext(data: buffer.baseAddress, width: image.width, height: image.height,
                                    bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space,
                                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
            context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        }
        return bytes
    }

    /// The picture's pixels, or nil when nothing could be drawn: the bitmap could not be made, or it stayed empty.
    /// Every snapshot is drawn on a background, so an empty bitmap means the picture could not be unpacked (a PNG
    /// is only unpacked when it is drawn, and that can fail on a machine short of memory).
    static func pixels(_ image: CGImage) -> [UInt8]? {
        var bytes = [UInt8](repeating: 0, count: image.width * image.height * 4)
        guard let space = CGColorSpace(name: CGColorSpace.sRGB) else { return nil }
        let drawn = bytes.withUnsafeMutableBytes { buffer -> Bool in
            guard let context = CGContext(data: buffer.baseAddress, width: image.width, height: image.height,
                                          bitsPerComponent: 8, bytesPerRow: image.width * 4, space: space,
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
            return true
        }
        guard drawn, bytes.contains(where: { $0 != 0 }) else { return nil }
        return bytes
    }

    /// The reference at `url`, unpacked and drawable, read a second time when the first read fails (MAR-380); nil
    /// when it cannot be read either time.
    static func readReference(at url: URL) -> CGImage? {
        for _ in 0..<2 {
            if let data = try? Data(contentsOf: url), let image = decode(data), pixels(image) != nil { return image }
        }
        return nil
    }

    static func png(_ image: CGImage) throws -> Data {
        let data = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(data, UTType.png.identifier as CFString, 1, nil)
        else { throw CocoaError(.fileWriteUnknown) }
        CGImageDestinationAddImage(destination, image, nil)
        guard CGImageDestinationFinalize(destination) else { throw CocoaError(.fileWriteUnknown) }
        return data as Data
    }

    /// The PNG in `data`, unpacked now rather than when it is first drawn; nil when the file is damaged or cut short.
    static func decode(_ data: Data) -> CGImage? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              CGImageSourceGetStatus(source) == .statusComplete,
              CGImageSourceGetStatusAtIndex(source, 0) == .statusComplete else { return nil }
        let options = [kCGImageSourceShouldCacheImmediately: true] as CFDictionary
        return CGImageSourceCreateImageAtIndex(source, 0, options)
    }
}
