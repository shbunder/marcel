/// What a pixel is painted with: one letter. `b` body, `d` its shade, `l` its light, `o` outline and eyes, `a` the
/// second colour, `A` its shade, `c` belly, `C` its shade, `i` inner ear, `p` blush, `S` shadow on the ground;
/// `AvatarPalette` has the rest.
typealias Ink = UInt8
/// A small drawing: rows of inks.
typealias Pixels = [[Ink]]

/// No ink: the pixel is left as it is. Written `.` in a drawing.
let empty: Ink = 46

func ink(_ letter: Unicode.Scalar) -> Ink { UInt8(ascii: letter) }

/// Rows of letters as pixels. A row shorter than the widest one is empty at its end.
func pixels(_ rows: [String]) -> Pixels {
    let width = rows.map(\.utf8.count).max() ?? 0
    return rows.map { Array($0.utf8) + [Ink](repeating: empty, count: width - $0.utf8.count) }
}

extension Pixels {
    var mirrored: Pixels { map { $0.reversed() } }
    var width: Int { first?.count ?? 0 }
    func recoloured(_ from: Ink, _ to: Ink) -> Pixels { map { $0.map { $0 == from ? to : $0 } } }
}

/// One piece of an animal at its place in the 32 × 32 box it is designed in.
struct PixelPart: Sendable {
    /// `full` draws an outline all round, `outer` only against the empty canvas.
    enum Outline { case full, outer, none }
    /// What the piece moves with.
    enum Group { case body, head, shadow }
    enum Tag { case ear, tail, wing }
    enum Side { case left, right }

    var x: Int, y: Int
    var pixels: Pixels
    var outline = Outline.full
    var shaded = true
    var lit = true
    var group = Group.body
    var tag: Tag?
    var side = Side.left
    /// Hair: an eye may run over it (owner, 2026-12-21). Set by a recipe's "hair": true.
    var hair = false
    /// Small pieces stay flat: shade on them reads as noise.
    private let isLarge: Bool
    var hasShade: Bool { shaded && isLarge }

    init(_ x: Int, _ y: Int, _ pixels: Pixels, outline: Outline = .full, shaded: Bool = true, lit: Bool = true,
         group: Group = .body, tag: Tag? = nil) {
        self.x = x
        self.y = y
        self.pixels = pixels
        self.outline = outline
        self.shaded = shaded
        self.lit = lit
        self.group = group
        self.tag = tag
        let columns = pixels.flatMap { row in row.indices.filter { row[$0] != empty } }
        let rows = pixels.indices.filter { row in pixels[row].contains { $0 != empty } }
        isLarge = columns.max()! - columns.min()! >= 4 && rows.last! - rows.first! >= 3
    }

    init(_ x: Int, _ y: Int, _ rows: [String], outline: Outline = .full, shaded: Bool = true, lit: Bool = true,
         group: Group = .body, tag: Tag? = nil) {
        self.init(x, y, AvatarKit.pixels(rows), outline: outline, shaded: shaded, lit: lit, group: group, tag: tag)
    }

    /// This piece and its mirror image on the other side.
    var andMirrored: [PixelPart] {
        var other = self
        other.x = PixelCanvas.box - x - pixels.width
        other.pixels = pixels.mirrored
        other.side = .right
        return [self, other]
    }
}

/// The square an avatar is drawn on. It is larger than the box an animal is designed in, so a hop, a twitching ear
/// or a mark beside the head is never cut off. A pixel that would still fall outside is counted in `lost`.
struct PixelCanvas: Equatable {
    /// The design box, which starts at (0, 0).
    static let box = 32
    static let size = 42
    private static let left = 5, above = 8

    private(set) var inks = [Ink](repeating: empty, count: size * size)
    private(set) var lost = 0

    /// Nil outside the canvas.
    private func index(_ x: Int, _ y: Int) -> Int? {
        let column = x + Self.left, row = y + Self.above
        guard (0..<Self.size).contains(column), (0..<Self.size).contains(row) else { return nil }
        return row * Self.size + column
    }

    /// The ink at a place, `empty` where nothing is drawn; nil outside the canvas.
    func ink(_ x: Int, _ y: Int) -> Ink? { index(x, y).map { inks[$0] } }

    /// Whether the animal is here: something is drawn, and it is not the shadow on the ground.
    func isTaken(_ x: Int, _ y: Int) -> Bool {
        guard let found = ink(x, y) else { return false }
        return found != empty && found != AvatarKit.ink("S")
    }

    mutating func put(_ x: Int, _ y: Int, _ ink: Ink) {
        if let index = index(x, y) { inks[index] = ink } else { lost += 1 }
    }

    /// Pixels as they are, without outline or shade.
    mutating func stamp(_ pixels: Pixels, _ x: Int, _ y: Int) {
        for (dy, row) in pixels.enumerated() {
            for (dx, ink) in row.enumerated() where ink != empty { put(x + dx, y + dy, ink) }
        }
    }

    /// A mark beside the head: it gets its own outline, corners included, so it reads on any background.
    mutating func float(_ pixels: Pixels, _ x: Int, _ y: Int) {
        let around = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)]
        outline(pixels, x, y, towards: around) { !$0 }
        stamp(pixels, x, y)
    }

    /// A piece of the animal, moved by (dx, dy): outline, then one shade at the bottom right and one light rim at the
    /// top left.
    mutating func draw(_ part: PixelPart, dx: Int = 0, dy: Int = 0) {
        let pixels = part.pixels, x = part.x + dx, y = part.y + dy
        if part.outline != .none {
            outline(pixels, x, y, towards: [(1, 0), (-1, 0), (0, 1), (0, -1)]) { part.outline == .full || !$0 }
        }
        for (row, line) in pixels.enumerated() {
            for (column, flat) in line.enumerated() where flat != empty {
                var ink = flat
                func inside(_ dx: Int, _ dy: Int) -> Bool { Self.has(pixels, column + dx, row + dy) }
                if part.hasShade, let shade = Self.shades[flat] {
                    if !inside(0, 1) || !inside(1, 0) {
                        ink = shade
                    } else if flat == AvatarKit.ink("b"), part.lit, !inside(0, -1) || !inside(-1, 0), inside(1, 1) {
                        ink = AvatarKit.ink("l")
                    }
                }
                put(x + column, y + row, ink)
            }
        }
    }

    /// Outline ink around every pixel of a drawing. `allowed` is told whether the animal is already at that place.
    private mutating func outline(_ pixels: Pixels, _ x: Int, _ y: Int, towards: [(Int, Int)],
                                  where allowed: (Bool) -> Bool) {
        for (row, line) in pixels.enumerated() {
            for (column, ink) in line.enumerated() where ink != empty {
                for (dx, dy) in towards where !Self.has(pixels, column + dx, row + dy) {
                    let px = x + column + dx, py = y + row + dy
                    if allowed(isTaken(px, py)) { put(px, py, AvatarKit.ink("o")) }
                }
            }
        }
    }

    private static let shades: [Ink: Ink] = [
        AvatarKit.ink("b"): AvatarKit.ink("d"), AvatarKit.ink("c"): AvatarKit.ink("C"),
        AvatarKit.ink("a"): AvatarKit.ink("A"),
    ]

    private static func has(_ pixels: Pixels, _ column: Int, _ row: Int) -> Bool {
        pixels.indices.contains(row) && pixels[row].indices.contains(column) && pixels[row][column] != empty
    }
}
