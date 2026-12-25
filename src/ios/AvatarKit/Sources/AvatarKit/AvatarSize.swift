import SwiftUI

/// The sizes the app shows the avatar at, in points. The box is square; the sprite sits in its middle.
public enum AvatarSize: CGFloat, CaseIterable, Sendable {
    case tiny = 24
    case small = 32
    case medium = 44
    case large = 120

    public var points: CGFloat { rawValue }

    /// Screen pixels per sprite pixel: the largest whole number that fits the frame in the box, and at least 1 so
    /// a sprite pixel is never dropped. Whole numbers keep every sprite pixel a crisp square.
    public func zoom(frameWidth: Int, frameHeight: Int, displayScale: CGFloat) -> Int {
        Self.zoom(box: points, frameWidth: frameWidth, frameHeight: frameHeight, displayScale: displayScale)
    }

    /// The same rule for a box of any size in points (a 44 pt box is 4× on a 3× screen for a 32 × 32 frame).
    public static func zoom(box points: CGFloat, frameWidth: Int, frameHeight: Int, displayScale: CGFloat) -> Int {
        let box = points * displayScale
        let fit = min(box / CGFloat(frameWidth), box / CGFloat(frameHeight))
        return max(1, Int(fit.rounded(.down)))
    }
}
