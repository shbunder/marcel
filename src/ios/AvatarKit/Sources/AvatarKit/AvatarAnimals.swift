/// How one animal is drawn: its pieces from back to front, and where its face goes. Built from a recipe; every place is
/// in the 32 × 32 box it is designed in.
struct AvatarAnimal: Sendable {
    struct Place: Equatable, Sendable {
        var x: Int, y: Int
        init(_ x: Int, _ y: Int) { self.x = x; self.y = y }
    }

    struct Face: Sendable {
        /// Top-left pixel of each eye.
        var eyeL: Place, eyeR: Place
        /// The middle of the mouth's top row.
        var mouth: Place
        var cheekL: Place, cheekR: Place
        /// Where a mark beside the head would like to float.
        var mark: Place

        static let round = Face(eyeL: Place(11, 12), eyeR: Place(19, 12), mouth: Place(16, 16), cheekL: Place(8, 15),
                                cheekR: Place(22, 15), mark: Place(27, 0))
    }

    enum Mouth: Sendable {
        /// Drawn on the face; `wider` repeats its two middle columns.
        case drawn(wider: Int)
        /// A crocodile's wide grin, with teeth.
        case toothy
        /// Two small fangs under a smile.
        case fangs
        /// Two front teeth under a smile.
        case buckTeeth
        /// The drawing has its own mouth, bill or beak: nothing is drawn over it.
        case inDrawing
        /// No mouth: the stand-in has only its eyes.
        case none
    }

    var parts: [PixelPart]
    var face: Face
    var mouth = Mouth.drawn(wider: 0)
    /// Always a little pink on the cheeks.
    var blushes = false
    /// Paws that type on the laptop, and their colour; nil for an animal without arms.
    var paws: Ink?
    /// How much lower the laptop sits.
    var laptopDrop = 0
    /// The small gestures its body can make: it has ears.
    var twitches = false
    /// It has a tail or wings that move.
    var wags = false

    /// The stand-in: no pieces, only the two eyes.
    static let standIn = AvatarAnimal(parts: [], face: .round, mouth: .none)
}

extension AvatarAnimal {
    /// A filled block with rounded corners: `top` and `bottom` list how far the first and last rows are pulled in.
    /// Without `bottom` the block is the same upside down.
    static func blob(_ width: Int, _ height: Int, _ letter: Unicode.Scalar, _ top: [Int] = [],
                     _ bottom: [Int]? = nil) -> Pixels {
        let bottom = bottom ?? top.reversed()
        return (0..<height).map { y in
            let fromTop = y < top.count ? top[y] : 0
            let last = y - (height - bottom.count)
            let inset = last >= 0 ? max(fromTop, bottom[last]) : fromTop
            let side = [Ink](repeating: empty, count: inset)
            return side + [Ink](repeating: ink(letter), count: width - 2 * inset) + side
        }
    }
}
