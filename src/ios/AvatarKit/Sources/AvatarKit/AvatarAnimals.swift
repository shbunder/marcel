/// How one animal is drawn: its pieces from back to front, and where its face goes. One fixed design per animal (the
/// owner, 2026-12-13); every place is in the 32 × 32 box it is designed in.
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
        /// The bill is the mouth. Its top-left pixel.
        case bill(Place)
    }

    var parts: [PixelPart]
    var face: Face
    var mouth = Mouth.drawn(wider: 0)
    /// Always a little pink on the cheeks.
    var blushes = false
    /// What it wears, drawn over the body. It moves with the head, or with the body for a long neck.
    var neckwear: PixelPart?
    /// Paws that type on the laptop, and their colour; nil for an animal without arms.
    var paws: Ink?
    /// How much lower the laptop sits.
    var laptopDrop = 0
    /// The small gestures its body can make.
    var twitches = false
    var wags = false
}

extension AvatarSpecies {
    var animal: AvatarAnimal {
        switch self {
        case .giraffe: .giraffe
        case .crocodile: .crocodile
        case .frog: .frog
        case .rabbit: .rabbit
        case .narwhal: .narwhal
        case .axolotl: .axolotl
        case .octopus: .octopus
        case .bat: .bat
        case .duck: .duck
        }
    }
}

extension AvatarAnimal {
    // MARK: Pieces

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

    /// Paint: no outline, no shade.
    private static func paint(_ x: Int, _ y: Int, _ rows: [String], on group: PixelPart.Group = .head,
                              tag: PixelPart.Tag? = nil) -> PixelPart {
        PixelPart(x, y, rows, outline: .none, shaded: false, group: group, tag: tag)
    }

    private static let shadow = PixelPart(7, 29, blob(18, 3, "S", [3], [3]), outline: .none, shaded: false,
                                          group: .shadow)
    private static let torso = PixelPart(9, 19, blob(14, 10, "b", [3, 1], [1]))
    private static let belly = PixelPart(12, 22, blob(8, 6, "c", [2], [1, 2]), outline: .none)
    private static let arms = PixelPart(6, 21, blob(4, 5, "b", [1], [1])).andMirrored

    private static let bow = PixelPart(13, 19, ["aa..aa", "aaAAaa", "aa..aa"])
    private static let scarf = PixelPart(11, 20, ["aaaaaaaaaa", "AAAAAAAAAA", "......aa..", "......aa.."], group: .head)

    // MARK: The nine animals

    static let giraffe = {
        var parts = [shadow]
        parts.append(PixelPart(25, 21, ["b.", "b.", "b.", "aa", "aa"], shaded: false, tag: .tail))
        parts.append(PixelPart(8, 20, blob(16, 9, "b", [3, 1], [1])))  // body
        parts += [paint(9, 22, ["aa", "aa"], on: .body), paint(21, 22, ["aa", "aa"], on: .body),
                  paint(10, 25, ["aa"], on: .body), paint(20, 25, ["aa"], on: .body)]
        parts += [PixelPart(10, 22, blob(4, 8, "b")), PixelPart(18, 22, blob(4, 8, "b"))]  // front legs
        parts += [paint(10, 29, ["aaaa"], on: .body), paint(18, 29, ["aaaa"], on: .body),  // hooves
                  paint(11, 24, ["a"], on: .body), paint(19, 25, ["a"], on: .body)]
        parts.append(PixelPart(13, 11, blob(6, 12, "b")))  // neck
        parts.append(paint(13, 14, ["aa....", "aa..aa", "....aa", "a.....", "a..aa.", "...aa.", "a....."], on: .body))
        parts += PixelPart(11, 0, ["aa", "aa", "bb", "bb"], shaded: false, group: .head).andMirrored  // horns
        parts += PixelPart(4, 5, blob(6, 3, "b", [1], [0]), group: .head, tag: .ear).andMirrored
        parts += paint(5, 6, ["iiii"], tag: .ear).andMirrored
        parts.append(PixelPart(9, 2, blob(14, 14, "b", [3, 1, 0], [0, 1, 2, 4]), group: .head))
        parts.append(PixelPart(11, 9, blob(10, 7, "c", [1, 0], [0, 1, 3]), outline: .none, lit: false, group: .head))
        parts += [paint(17, 3, ["aa", "aa"]), paint(10, 3, ["aa"]), paint(13, 9, ["d....d"])]  // spots, nostrils
        return AvatarAnimal(
            parts: parts,
            face: .init(eyeL: .init(12, 6), eyeR: .init(18, 6), mouth: .init(16, 11), cheekL: .init(10, 9),
                        cheekR: .init(20, 9), mark: .init(27, 0)),
            neckwear: bow, twitches: true, wags: true)
    }()

    static let crocodile = {
        var parts = [shadow]
        parts.append(PixelPart(21, 19, ["....a..", "...abb.", "..abbbb", ".abbbbb", "bbbbbb.", "bbbbb.."], tag: .tail))
        parts += [torso, belly]
        parts += PixelPart(8, 26, blob(6, 4, "b", [1], [0])).andMirrored  // feet
        parts += paint(8, 28, ["aaaaaa", "aaaaaa"], on: .body).andMirrored  // only the toes
        parts += arms
        parts.append(paint(13, 22, ["CCCCCC", "......", "CCCCCC", "......"], on: .body))  // belly plates
        parts.append(PixelPart(5, 6, blob(22, 8, "b", [2, 0], [0]), group: .head))  // skull
        parts.append(PixelPart(7, 10, blob(18, 10, "b", [0], [0, 1, 3]), outline: .outer, lit: false, group: .head))
        parts += PixelPart(7, 2, blob(7, 7, "b", [2, 0], [0]), outline: .outer, shaded: false,  // eye bumps
                           group: .head).andMirrored
        parts.append(paint(14, 13, ["d..d"]))  // nostrils
        return AvatarAnimal(
            parts: parts,
            face: .init(eyeL: .init(10, 4), eyeR: .init(20, 4), mouth: .init(16, 15), cheekL: .init(7, 12),
                        cheekR: .init(23, 12), mark: .init(28, 0)),
            mouth: .toothy, paws: ink("b"), wags: true)
    }()

    static let frog = {
        var parts = [shadow]
        parts += PixelPart(4, 20, blob(7, 9, "b", [2, 1], [1, 2])).andMirrored  // big folded hind legs
        parts += [torso, PixelPart(12, 21, blob(8, 7, "c", [2], [1, 2]), outline: .none)]
        parts += PixelPart(3, 27, blob(7, 3, "a", [1], [0])).andMirrored  // long flat feet, out to the sides
        parts += PixelPart(11, 26, blob(4, 4, "b", [1], [0])).andMirrored  // hands, together in front
        parts += PixelPart(7, 3, blob(8, 7, "b", [2, 1], [0]), group: .head).andMirrored  // eye bumps
        parts.append(PixelPart(4, 7, blob(24, 13, "b", [4, 1, 0], [0, 1, 3]), group: .head))  // a wide head
        parts += PixelPart(8, 4, blob(6, 4, "c", [1], [0]), outline: .none, shaded: false, group: .head).andMirrored
        parts += paint(7, 8, ["bbbbbbbb"]).andMirrored
        return AvatarAnimal(
            parts: parts,
            face: .init(eyeL: .init(10, 5), eyeR: .init(20, 5), mouth: .init(16, 15), cheekL: .init(7, 13),
                        cheekR: .init(23, 13), mark: .init(28, 0)),
            mouth: .drawn(wider: 1), paws: ink("b"))
    }()

    static let rabbit = {
        var parts = [shadow, torso, belly]
        parts += PixelPart(6, 26, blob(8, 4, "b", [1], [0])).andMirrored  // long feet
        parts += arms
        parts += PixelPart(9, -4, blob(5, 13, "b", [1], [0]), group: .head, tag: .ear).andMirrored  // ears stand up
        parts += paint(11, -2, [String](repeating: "i", count: 8), tag: .ear).andMirrored
        parts.append(PixelPart(6, 6, blob(20, 15, "b", [4, 2, 1, 1], [1, 1, 2, 4]), group: .head))
        parts.append(PixelPart(13, 14, blob(6, 4, "c", [1], [1]), outline: .none, group: .head))  // a soft muzzle
        parts.append(paint(15, 14, ["ii"]))  // nose
        return AvatarAnimal(parts: parts, face: .round, mouth: .buckTeeth, blushes: true, neckwear: scarf,
                            paws: ink("b"), twitches: true)
    }()

    static let narwhal = {
        let tusk = ["c."] + (1..<12).map { ["cc", "ca", "ac"][($0 - 1) % 3] }  // its spiral
        var parts = [shadow]
        parts.append(PixelPart(27, 12, ["aa...aa", "abb.bba", ".bbbbb.", "..bbb..", ".bbb...", "bbb...."],  // the fluke
                               group: .head, tag: .tail))
        parts += PixelPart(2, 20, [".bb", "bbb", "bbb", "bb."], group: .head).andMirrored  // flippers
        parts.append(PixelPart(15, -2, tusk, shaded: false, group: .head))
        parts.append(PixelPart(5, 9, blob(22, 20, "b", [6, 4, 2, 1, 1], [1, 1, 2, 3, 5]), group: .head))  // round body
        parts.append(PixelPart(10, 23, blob(12, 6, "c", [2, 1], [0, 1, 3]), outline: .none, shaded: false, group: .head))
        parts += [paint(9, 13, ["aa"]), paint(21, 12, ["a"]), paint(12, 11, ["a"])]
        return AvatarAnimal(
            parts: parts,
            face: .init(eyeL: .init(10, 16), eyeR: .init(20, 16), mouth: .init(16, 20), cheekL: .init(7, 19),
                        cheekR: .init(23, 19), mark: .init(27, 5)),
            blushes: true, laptopDrop: 2, wags: true)
    }()

    static let axolotl = {
        func gill(_ x: Int, _ y: Int, _ rows: [String]) -> [PixelPart] {  // three on each side; they flutter
            PixelPart(x, y, rows, shaded: false, group: .head, tag: .ear).andMirrored
        }
        var parts = [shadow]
        parts.append(PixelPart(22, 19, ["....a", "...ab", "..abb", ".abbb", "bbbb.", "bbb.."], tag: .tail))  // a fin
        parts += [torso, belly]
        parts += PixelPart(8, 26, blob(6, 4, "b", [1], [0])).andMirrored  // feet
        parts += arms
        parts += gill(1, 4, ["ii", ".aa", "..aa", "...aa", "....aa"])
        parts += gill(-1, 11, ["iaaaa", "iaaaa"])
        parts += gill(0, 15, ["....aa", "...aa", "..aa", ".aa", "ii"])
        parts.append(PixelPart(4, 8, blob(24, 12, "b", [3, 1, 0], [0, 1, 3]), group: .head))  // a wide, flat head
        return AvatarAnimal(
            parts: parts,
            face: .init(eyeL: .init(9, 12), eyeR: .init(21, 12), mouth: .init(16, 15), cheekL: .init(6, 15),
                        cheekR: .init(24, 15), mark: .init(28, 2)),
            mouth: .drawn(wider: 1), blushes: true, paws: ink("b"), twitches: true, wags: true)
    }()

    static let octopus = {
        /// The last three rows of an arm are in the second colour.
        func tipped(_ arm: Pixels) -> Pixels {
            Array(arm.dropLast(3)) + Pixels(arm.suffix(3)).recoloured(ink("b"), ink("a"))
        }
        var parts = [shadow]
        parts += PixelPart(1, 19, tipped(pixels(["...bb", "..bbb", ".bbb.", "bbb..", "bb...", "bbb..", ".bb.."])),
                           tag: .tail).andMirrored  // two arms curl out
        parts += PixelPart(6, 18, tipped(blob(4, 11, "b", [0], [0, 1]))).andMirrored  // four hang down
        parts += PixelPart(11, 18, tipped(blob(4, 12, "b", [0], [0, 1]))).andMirrored
        for (x, y) in [(7, 21), (8, 24), (12, 22), (13, 25)] {  // suckers
            parts += paint(x, y, ["i"], on: .body).andMirrored
        }
        parts.append(PixelPart(6, 3, blob(20, 17, "b", [5, 3, 2, 1, 1], [0, 1, 2]), group: .head))  // a big dome
        parts += [paint(9, 6, ["aa"]), paint(20, 5, ["aa", "a."]), paint(23, 9, ["a"])]
        return AvatarAnimal(
            parts: parts,
            face: .init(eyeL: .init(11, 11), eyeR: .init(19, 11), mouth: .init(16, 15), cheekL: .init(8, 14),
                        cheekR: .init(22, 14), mark: .init(27, 0)),
            wags: true)
    }()

    static let bat = {
        var parts = [shadow]
        parts += PixelPart(1, 17, [".....bbbbb", "...bbbbbbb", ".bbbbbbbbb", "bbbbbbbbbb", "aaaaaaaaaa", "aa.aaa.aaa",
                                   "a...a...a."], tag: .wing).andMirrored
        parts.append(PixelPart(11, 19, blob(10, 9, "b", [2, 1], [1])))  // a small body
        parts.append(PixelPart(13, 22, blob(6, 5, "c", [1], [1, 2]), outline: .none))
        parts += PixelPart(11, 27, blob(4, 3, "a", [1], [0])).andMirrored  // feet
        let ear = ["b.......", "bb......", "bbb.....", "bbbb....", "bbbbb...", "bbbbbb..", "bbbbbbb.", "bbbbbbbb", "bbbbbbbb"]
        parts += PixelPart(3, -1, ear, group: .head, tag: .ear).andMirrored
        parts += paint(4, 1, ["i.....", "ii....", "iii...", "iiii..", "iiiii."], tag: .ear).andMirrored
        parts.append(PixelPart(6, 6, blob(20, 14, "b", [2, 1], [1, 2, 3, 5, 7]), group: .head))
        parts.append(paint(15, 15, ["ii"]))  // nose
        return AvatarAnimal(parts: parts, face: .round, mouth: .fangs, twitches: true, wags: true)
    }()

    static let duck = {
        var parts = [shadow]
        parts.append(PixelPart(23, 17, ["..b", ".bb", "bbb", "bb."], tag: .tail))  // tail feathers, turned up
        parts.append(PixelPart(7, 17, blob(18, 12, "b", [4, 2, 1], [1, 2, 3])))  // a plump body
        parts.append(PixelPart(11, 20, blob(10, 8, "c", [2, 1], [1, 2]), outline: .none))
        parts += PixelPart(5, 20, blob(4, 6, "b", [1], [1]), tag: .wing).andMirrored  // folded wings
        parts += PixelPart(9, 28, [".aaa.", "aaaaa"]).andMirrored  // webbed feet
        parts.append(PixelPart(14, 2, [".bb.", "bbbb"], group: .head))  // a crest
        parts.append(PixelPart(8, 3, blob(16, 15, "b", [4, 2, 1], [1, 2, 4]), group: .head))
        parts.append(PixelPart(11, 12, [".aaaaaaaa.", "aaaaaaaaaa", ".aaaaaaaa."], shaded: false, group: .head))  // bill
        parts.append(paint(14, 12, ["A..A"]))  // nostrils
        return AvatarAnimal(
            parts: parts,
            face: .init(eyeL: .init(10, 7), eyeR: .init(20, 7), mouth: .init(16, 13), cheekL: .init(9, 11),
                        cheekR: .init(21, 11), mark: .init(27, 0)),
            mouth: .bill(.init(11, 12)), wags: true)
    }()
}
