import CoreGraphics
@testable import AvatarKit

/// The fifteen ready-made avatars, one look each.
let oneOfEach: [AvatarLook] = AvatarLook.readyMade.joined().map { $0 }

extension PixelCanvas {
    /// The letter at a place: `.` where nothing is drawn, `!` outside the canvas.
    func letter(_ x: Int, _ y: Int) -> String { ink(x, y).map { String(UnicodeScalar($0)) } ?? "!" }

    /// The whole picture as lines of letters.
    var text: String {
        stride(from: 0, to: inks.count, by: Self.size)
            .map { String(decoding: inks[$0..<($0 + Self.size)], as: UTF8.self) }.joined(separator: "\n")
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
