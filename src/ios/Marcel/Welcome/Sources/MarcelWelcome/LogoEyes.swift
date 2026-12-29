import Foundation

/// The logo's two eyes, in pixels of the logo, which is 12 wide: each eye 2 wide and 4 high, 2 between them, with a white
/// pixel in the corner (MAR-371). They move and shut in half pixels, so they stay pixel art.
struct LogoEyes: Equatable, Sendable {
    enum Lids: Sendable { case open, half, shut, smile }

    /// How many pixels the logo is wide.
    static let across = 12.0
    static let high = 4.0
    private static let wide = 2.0, between = 2.0

    var lids = Lids.open
    /// How far they look to the right and down; 0, 0 looks at you.
    var x = 0.0, y = 0.0

    /// One filled block, measured from the point between the eyes.
    struct Block: Equatable, Sendable {
        var x, y, width, height: Double
        /// The white of the eye; any other is the eye's brown.
        var glint: Bool

        init(_ x: Double, _ y: Double, _ width: Double, _ height: Double, glint: Bool = false) {
            (self.x, self.y, self.width, self.height, self.glint) = (x, y, width, height, glint)
        }
    }

    /// Both eyes, the left one first; a white after its eye.
    var blocks: [Block] {
        [-Self.between / 2 - Self.wide, Self.between / 2].flatMap { eye(left: $0 + x, top: y - Self.high / 2) }
    }

    private func eye(left: Double, top: Double) -> [Block] {
        let wide = Self.wide, high = Self.high
        switch lids {
        case .open:
            // The white is at the top right, and moves to the side they look at.
            return [Block(left, top, wide, high),
                    Block(x < 0 ? left : left + wide - 1, y > 1 ? top + high - 1 : top, 1, 1, glint: true)]
        case .half:
            return [Block(left, top + high / 2, wide, high / 2)]
        case .shut:
            return [Block(left, top + high - 1, wide, 0.5)]
        case .smile:
            let middle = top + high / 2
            return [Block(left + 0.5, middle - 0.5, wide - 1, 0.5), Block(left, middle, 0.5, 1),
                    Block(left + wide - 0.5, middle, 0.5, 1)]
        }
    }
}
