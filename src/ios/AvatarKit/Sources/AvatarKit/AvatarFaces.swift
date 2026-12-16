/// The faces an avatar can make.
enum AvatarMood: String, CaseIterable, Sendable {
    case neutral, cocky, happy, laughing, love, excited, wink, calm, thinking, working, talking, surprised, startled
    case waiting, worried, grumpy, drowsy, yawn, yawnEdge, sleepy, singing

    var eyes: AvatarEyes {
        switch self {
        case .neutral, .cocky, .wink, .thinking, .talking, .waiting, .worried: .open
        case .happy, .laughing: .happy
        case .love: .heart
        case .excited: .star
        case .calm, .sleepy, .singing: .calm
        case .working: .small
        case .surprised, .startled: .wide
        case .grumpy, .drowsy: .half
        case .yawn, .yawnEdge: .closed
        }
    }

    /// The right eye, which differs only in a wink.
    var rightEye: AvatarEyes { self == .wink ? .closed : eyes }

    /// The mouth for each beat; more than one is a mouth that moves.
    var mouths: [AvatarMouth] {
        switch self {
        case .neutral, .love, .calm, .working, .waiting: [.smile]
        case .cocky: [.smirk]
        case .happy, .excited: [.grin]
        case .laughing: [.laugh, .laughLess]
        case .wink: [.tongue]
        case .thinking, .drowsy: [.flat]
        case .talking: [.open, .smile, .small, .smile]
        case .surprised, .yawn: [.round]
        case .startled, .yawnEdge, .sleepy: [.small]
        case .worried: [.wavy]
        case .grumpy: [.frown]
        case .singing: [.open, .open, .small, .small]
        }
    }

    var brows: AvatarBrows? {
        switch self {
        case .thinking, .waiting: .raised
        case .worried: .sad
        case .grumpy: .flat
        default: nil
        }
    }

    var blushes: Bool { [.happy, .laughing, .love, .excited, .calm, .singing].contains(self) }

    /// What floats beside the head.
    var mark: AvatarMark? {
        switch self {
        case .love: .heart
        case .excited: .sparkle
        case .surprised, .waiting: .alert
        case .worried: .sweat
        case .sleepy: .zzz
        case .singing: .note
        default: nil
        }
    }

    var hasLaptop: Bool { self == .working }

    /// Whether the picture changes from beat to beat while the pose stays the same.
    var moves: Bool { mark != nil || hasLaptop || mouths.count > 1 }
}

/// Eyes are drawn for the left one, from its top-left pixel. The right eye is the mirror image, except that a shine
/// stays on the same side.
enum AvatarEyes: Sendable {
    /// The icon's eye: two wide, three tall, a white light at the top right (ADR-015).
    case open
    case small, blink, happy, calm, half, wide, star, heart, closed

    var pixels: Pixels {
        switch self {
        case .open: AvatarKit.pixels(["ow", "oo", "oo"])
        case .small: AvatarKit.pixels(["oo", "oo"])
        case .blink: AvatarKit.pixels(["oo"])
        case .happy: AvatarKit.pixels([".oo.", "o..o"])
        case .calm: AvatarKit.pixels(["o..o", ".oo."])
        case .half: AvatarKit.pixels(["oooo", ".oo."])
        case .wide: AvatarKit.pixels([".oo.", "owwo", "owoo", ".oo."])
        case .star: AvatarKit.pixels(["..y..", ".yyy.", "yyyyy", ".y.y."])
        case .heart: AvatarKit.pixels(["hh.hh", "hhhhh", ".hhh.", "..h.."])
        case .closed: AvatarKit.pixels(["oooo"])
        }
    }

    /// How far the drawing starts from the eye's top-left pixel.
    var offset: (x: Int, y: Int) {
        switch self {
        case .open: (0, 0)
        case .small: (0, 1)
        case .blink: (0, 2)
        case .happy, .calm, .half, .closed: (-1, 1)
        case .wide: (-1, -1)
        case .star, .heart: (-2, -1)
        }
    }

    var sameOnTheRight: Bool { self == .open || self == .wide }
    var canBlink: Bool { self == .open || self == .small || self == .half }
    /// Eyes that can look somewhere.
    var canLook: Bool { self == .open || self == .small || self == .blink }
}

/// Brows sit above the eye; drawn for the left one, mirrored for the right.
enum AvatarBrows: Sendable {
    case raised, sad, flat

    var pixels: Pixels {
        switch self {
        case .raised: AvatarKit.pixels([".oo."])
        case .sad: AvatarKit.pixels(["..oo", "oo.."])
        case .flat: AvatarKit.pixels(["oooo"])
        }
    }

    /// Rows above the eye. Every brow starts one pixel to its left.
    var above: Int {
        switch self {
        case .raised: 3
        case .sad: 2
        case .flat: 1
        }
    }
}

/// Mouths are centred on the middle of the face.
enum AvatarMouth: Sendable {
    case smile, flat, grin, laugh, laughLess, open, round, frown, wavy, tongue, smirk, small

    var pixels: Pixels {
        switch self {
        case .smile: AvatarKit.pixels([".o..o.", "..oo.."])
        case .flat: AvatarKit.pixels(["..oo.."])
        case .grin: AvatarKit.pixels([".oooo.", ".orro.", "..oo.."])
        case .laugh: AvatarKit.pixels(["oooooo", "orrrro", ".oRRo.", "..oo.."])
        case .laughLess: AvatarKit.pixels([".oooo.", "orrrro", ".oRRo.", "..oo.."])
        case .open: AvatarKit.pixels(["..oo..", ".orro.", "..oo.."])
        case .round: AvatarKit.pixels(["..oo..", ".orro.", ".orro.", "..oo.."])
        case .frown: AvatarKit.pixels(["..oo..", ".o..o."])
        case .wavy: AvatarKit.pixels([".o.o..", "o.o.o."])
        case .tongue: AvatarKit.pixels([".o..o.", "..oo..", "..RR.."])
        case .smirk: AvatarKit.pixels(["....o.", ".ooo.."])
        case .small: AvatarKit.pixels(["..oo..", "..oo.."])
        }
    }

    /// A wider mouth repeats the two middle columns. A small round one stays small.
    func pixels(wider times: Int) -> Pixels {
        guard self != .small else { return pixels }
        return pixels.map { row in
            let middle = row.count / 2
            return row[..<middle] + (0..<times).flatMap { _ in row[(middle - 1)...middle] } + row[middle...]
        }
    }

    /// For a bill: whether its lower half drops.
    var isOpen: Bool { [.open, .round, .laugh, .laughLess, .grin].contains(self) }
}

/// A mark that floats beside the head, and moves with the beat.
enum AvatarMark: CaseIterable, Sendable {
    case alert, zzz, heart, sparkle, note
    /// A drop on the temple.
    case sweat

    /// Its pixels at a beat, and how far it bobs down.
    func drawing(beat: Int) -> (pixels: Pixels, dy: Int) {
        let first = beat % 4 < 2
        switch self {
        case .alert: return (pixels(["yy", "yy", "yy", "..", "yy"]), first ? 0 : -1)
        case .zzz:
            return (pixels(beat % 8 < 4 ? ["..yyy", "...y.", "..yyy", "yy...", "yy..."]
                                        : [".yyy.", "..y..", ".yyy.", ".....", "yy..."]), 0)
        case .heart:
            return (pixels(first ? ["hh.hh", "hhhhh", ".hhh.", "..h.."] : [".....", ".h.h.", ".hhh.", "..h.."]), 0)
        case .sparkle: return (pixels(first ? ["..y..", ".yyy.", "..y.."] : ["y...y", ".....", "y...y"]), 0)
        case .note: return (pixels([".yyy", ".y.y", ".y.y", "yy.y", "yy.."]), first ? 0 : -1)
        case .sweat: return (pixels([".t.", "ttt", "tTt", ".t."]), first ? 0 : 1)
        }
    }
}
