import Foundation

/// A ready-made avatar as data: one recipe, format version 1 (`Resources/recipes/<animal>.json`). The reader parses it,
/// draws it, and runs the rules on the picture. A recipe that breaks one is refused with a `RecipeError`, and the
/// caller shows the stand-in instead; bad data never crashes the app.
struct AvatarRecipe: Sendable {
    static let version = 1

    /// The animal's name, which is its short code (`giraffe`).
    let name: String
    /// What VoiceOver says, e.g. "a golden giraffe with a bow".
    let words: String
    /// The animal's own main colour, as drawn (not the app's bubble colour).
    let main: AvatarColour
    let animal: AvatarAnimal
    /// The app's colours for this recipe: the light and the dark background.
    let light: AvatarPalette
    let dark: AvatarPalette
}

enum RecipeError: Error, Equatable {
    case notJSON
    case wrongVersion
    case badField(String)
    case breaksRule(String)
}

/// The pixel letters a recipe may use in its parts. Each one gets its own private ink, so it never meets the app's
/// own inks; `w` (white) and `S` (the shadow on the ground) are the app's. `a` and `A` are the accessory's colour only.
private let recipeLetters = Array("bBcdefxEFXgiykr")

/// Where a part or the accessory may start, in design-box units. Far beyond the canvas, so a bad number is refused
/// before any drawing arithmetic can overflow; a piece that still falls off the canvas is counted and refused by the rules.
private let reach = -64...64

func recipeInk(_ letter: Character) -> Ink? {
    if letter == "." { return empty }
    if letter == "w" || letter == "S" || letter == "a" || letter == "A" { return ink(letter.unicodeScalars.first!) }
    guard let index = recipeLetters.firstIndex(of: letter) else { return nil }
    return UInt8(0x80 + index)
}

/// Rows of recipe letters as pixels; nil when a letter is not one of the recipe's.
private func recipePixels(_ rows: [String], allowAccessory: Bool) -> Pixels? {
    var out: Pixels = []
    for row in rows {
        var line: [Ink] = []
        for letter in row {
            guard let found = recipeInk(letter), allowAccessory || (letter != "a" && letter != "A") else { return nil }
            line.append(found)
        }
        out.append(line)
    }
    let drawn = out.contains { line in line.contains { $0 != empty } }
    guard !out.isEmpty, !out.contains(where: { $0.isEmpty }), drawn else { return nil }
    // a row shorter than the widest is empty at its end, so a mirror image keeps every row in its place
    let width = out.map(\.count).max()!
    return out.map { $0 + [Ink](repeating: empty, count: width - $0.count) }
}

/// A filled block with rounded corners, the way `AvatarAnimal.blob` draws one, as rows of letters.
private func blobRows(_ width: Int, _ height: Int, _ letter: Character, _ top: [Int], _ bottom: [Int]?) -> [String] {
    let bottom = bottom ?? top.reversed()
    return (0..<height).map { y in
        let fromTop = y < top.count ? top[y] : 0
        let last = y - (height - bottom.count)
        let inset = last >= 0 ? max(fromTop, bottom[last]) : fromTop
        let side = String(repeating: ".", count: inset)
        return side + String(repeating: String(letter), count: max(0, width - 2 * inset)) + side
    }
}

extension AvatarRecipe {
    /// Reads a recipe. Throws when the data is not JSON, is another version, or breaks a rule of the picture.
    static func read(_ data: Data) throws -> AvatarRecipe {
        guard let object = try? JSONSerialization.jsonObject(with: data), let json = object as? [String: Any]
        else { throw RecipeError.notJSON }
        guard json["version"] as? Int == version else { throw RecipeError.wrongVersion }
        let name = try text(json, "name")
        guard !name.isEmpty, name.allSatisfy({ ("a"..."z").contains($0) }) else { throw RecipeError.badField("name") }
        let words = try text(json, "words")
        let colours = try dictionary(json, "colours")
        let main = try colour(try text(colours, "main"))
        var extra: [Character: AvatarColour] = [:]
        if let more = colours["extra"] as? [String: String] {
            for (letter, hex) in more {
                guard ["e", "f", "x"].contains(letter), let letter = letter.first else {
                    throw RecipeError.badField("extra")
                }
                extra[letter] = try colour(hex)
            }
        }
        guard extra.count <= 3 else { throw RecipeError.badField("extra") }
        let app = try dictionary(colours, "app")
        let wheel = try integer(app, "wheel"), shift = try integer(app, "shift")
        guard (0...345).contains(wheel), wheel % 15 == 0, [0, -15, 15].contains(shift) else {
            throw RecipeError.badField("app")
        }

        let palette = AvatarPalette(wheel: Double(wheel), shift: shift)
        let light = palette.recipe(main: main, extra: extra, background: .light)
        let dark = palette.recipe(main: main, extra: extra, background: .dark)

        let face = try dictionary(json, "face")
        let eyeL = try place(face, "eyeL"), eyeR = try place(face, "eyeR"), mouthAt = try place(face, "mouth")
        let mouth = try mouthKind(json["mouth"] as? String, at: mouthAt)

        let jsonParts = json["parts"] as? [[String: Any]] ?? []
        var groups = try jsonParts.map(part)
        guard !groups.isEmpty else { throw RecipeError.badField("parts") }
        let accessory = try dictionary(json, "accessory")
        let (kind, width) = (try text(accessory, "kind"), try integer(accessory, "w"))
        let at = try place(accessory, "x", "y")
        guard let fixed = AccessoryKind(rawValue: kind), (4...16).contains(width) else {
            throw RecipeError.badField("accessory")
        }
        let piece = try fixed.piece(rows: fixed.rows(width: width), at: at)
        // A neck piece goes just before the first head block at least 12 wide, as the trial's `wear.js` placed it.
        let neck = jsonParts.firstIndex(where: AvatarRecipe.isWideHead) ?? groups.count
        groups.insert([piece], at: fixed.isNeck ? neck : groups.count)
        let parts = groups.flatMap { $0 }

        let animal = AvatarAnimal(
            parts: parts,
            face: .init(eyeL: eyeL, eyeR: eyeR, mouth: mouthAt,
                        cheekL: .init(eyeL.x - 2, eyeL.y + 3), cheekR: .init(eyeR.x + 2, eyeR.y + 3),
                        mark: .init(27, 0)),
            mouth: mouth,
            paws: (json["arms"] as? Bool ?? true) ? recipeInk("b") : nil,
            twitches: parts.contains { $0.tag == .ear },
            wags: parts.contains { $0.tag != nil })
        let recipe = AvatarRecipe(name: name, words: words, main: main, animal: animal, light: light, dark: dark)
        try recipe.checkRules(eyes: [eyeL, eyeR], main: main, palette: light)
        return recipe
    }

    /// The rules of the picture, run on the drawing itself: nothing cut off, standing or hopping; one piece; each eye on
    /// one surface that the dark eye shows on; the main colour shows on the dark background; 10 accessory pixels.
    private func checkRules(eyes: [AvatarAnimal.Place], main: AvatarColour, palette: AvatarPalette) throws {
        let still = AvatarRecipe.picture(animal.parts, dy: 0), hop = AvatarRecipe.picture(animal.parts, dy: -1)
        // not shown: a broken rule, for the tests; the app shows the stand-in
        guard still.lost == 0, hop.lost == 0 else { throw RecipeError.breaksRule("cut off") }
        for index in still.inks.indices where still.inks[index] != empty && still.inks[index] != ink("S") {
            let y = index / PixelCanvas.size - 8
            // not shown: a broken rule, for the tests; the app shows the stand-in
            if y >= PixelCanvas.box { throw RecipeError.breaksRule("below the ground line") }
        }
        // not shown: a broken rule, for the tests; the app shows the stand-in
        guard AvatarRecipe.islands(in: still) == 1 else { throw RecipeError.breaksRule("more than one piece") }
        let outline = palette.colour(of: ink("o"))
        // an eye may run over hair (owner, 2026-12-21), on any avatar; anything else under it is one surface
        let hair = AvatarRecipe.picture(animal.parts.filter(\.hair), dy: 0)
        for eye in eyes {
            var body: Set<Ink> = [], onHair: Set<Ink> = []
            for y in eye.y..<(eye.y + 3) { for x in eye.x..<(eye.x + 2) {
                let here = still.ink(x, y) ?? empty
                let isHair = here != empty && here != ink("o") && here != ink("S") && hair.ink(x, y) == here
                if isHair { onHair.insert(here) } else { body.insert(here) }
            } }
            guard body.count <= 1, !body.contains(empty), !body.contains(ink("o")), !body.contains(ink("S")),
                  let found = body.first ?? onHair.first
            // not shown: a broken rule, for the tests; the app shows the stand-in
            else { throw RecipeError.breaksRule("an eye does not sit on one surface") }
            guard contrast(palette.colour(of: found), outline) >= 3 else {
                // not shown: a broken rule, for the tests; the app shows the stand-in
                throw RecipeError.breaksRule("an eye is hard to see")
            }
        }
        // not shown: a broken rule, for the tests; the app shows the stand-in
        guard contrast(main, AvatarColour(hex: 0x262425)) >= 3 else { throw RecipeError.breaksRule("main colour too dark") }
        let accessoryPixels = still.inks.filter { $0 == ink("a") || $0 == ink("A") }.count
        // not shown: a broken rule, for the tests; the app shows the stand-in
        guard accessoryPixels >= 10 else { throw RecipeError.breaksRule("too few accessory pixels") }
    }

    /// The parts drawn, with the same outline and no shade, as the picture is drawn.
    private static func picture(_ parts: [PixelPart], dy: Int) -> PixelCanvas {
        var canvas = PixelCanvas()
        for part in parts { canvas.draw(part, dx: 0, dy: dy) }
        return canvas
    }

    /// How many pieces the animal is in, with a pixel touching another counting as one piece.
    private static func islands(in canvas: PixelCanvas) -> Int {
        var seen = Set<Int>(), count = 0
        let columns = -5..<(PixelCanvas.size - 5), rows = -8..<(PixelCanvas.size - 8)
        for y in rows { for x in columns where canvas.isTaken(x, y) && !seen.contains(x * 1000 + y) {
            count += 1
            var stack = [(x, y)]
            seen.insert(x * 1000 + y)
            while let (cx, cy) = stack.popLast() {
                for dx in -1...1 { for dy in -1...1 where !(dx == 0 && dy == 0) {
                    let nx = cx + dx, ny = cy + dy
                    if canvas.isTaken(nx, ny), !seen.contains(nx * 1000 + ny) {
                        seen.insert(nx * 1000 + ny)
                        stack.append((nx, ny))
                    }
                } }
            }
        } }
        return count
    }

    // MARK: Reading the JSON

    private static func dictionary(_ json: [String: Any], _ key: String) throws -> [String: Any] {
        guard let found = json[key] as? [String: Any] else { throw RecipeError.badField(key) }
        return found
    }

    private static func text(_ json: [String: Any], _ key: String) throws -> String {
        guard let found = json[key] as? String else { throw RecipeError.badField(key) }
        return found
    }

    private static func integer(_ json: [String: Any], _ key: String) throws -> Int {
        guard let number = json[key] as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else {
            throw RecipeError.badField(key)
        }
        return number.intValue
    }

    private static func place(_ json: [String: Any], _ key: String) throws -> AvatarAnimal.Place {
        guard let pair = json[key] as? [Any], pair.count == 2, let x = pair[0] as? NSNumber, let y = pair[1] as? NSNumber
        else { throw RecipeError.badField(key) }
        guard (0..<PixelCanvas.box).contains(x.intValue), (0..<PixelCanvas.box).contains(y.intValue) else {
            throw RecipeError.badField(key)
        }
        return .init(x.intValue, y.intValue)
    }

    private static func place(_ json: [String: Any], _ xKey: String, _ yKey: String) throws -> AvatarAnimal.Place {
        let x = try integer(json, xKey), y = try integer(json, yKey)
        guard reach.contains(x), reach.contains(y) else { throw RecipeError.badField(xKey) }
        return .init(x, y)
    }

    private static func colour(_ hex: String) throws -> AvatarColour {
        guard hex.count == 7, hex.first == "#", hex.dropFirst().allSatisfy(\.isHexDigit),
              let value = Int(hex.dropFirst(), radix: 16) else {
            throw RecipeError.badField("colour")
        }
        return AvatarColour(hex: value)
    }

    private static func mouthKind(_ kind: String?, at place: AvatarAnimal.Place) throws -> AvatarAnimal.Mouth {
        switch kind {
        case "drawn": .drawn(wider: 0)
        case "toothy": .toothy
        case "fangs": .fangs
        case "buckTeeth": .buckTeeth
        case "bill": .inDrawing  // the drawing has its own bill or mouth: nothing is drawn over it
        default: throw RecipeError.badField("mouth")
        }
    }

    /// A head block at least 12 wide, the part a neck piece goes in front of.
    static func isWideHead(_ json: [String: Any]) -> Bool {
        guard json["group"] as? String == "head", let block = json["blob"] as? [String: Any],
              let width = block["w"] as? NSNumber else { return false }
        return width.intValue >= 12
    }

    /// One part, and its mirror image across the centre line when it says so.
    private static func part(_ json: [String: Any]) throws -> [PixelPart] {
        let x = try integer(json, "x"), y = try integer(json, "y")
        guard reach.contains(x), reach.contains(y) else { throw RecipeError.badField("place") }
        let rows: [String]
        if let given = json["rows"] as? [String] {
            rows = given
        } else if let block = json["blob"] as? [String: Any] {
            let letter = try text(block, "letter")
            guard letter.count == 1, let width = (try? integer(block, "w")), let height = (try? integer(block, "h")),
                  (1...32).contains(width), (1...32).contains(height)
            else { throw RecipeError.badField("blob") }
            let top = (block["top"] as? [Int]) ?? [], bottom = block["bottom"] as? [Int]
            // each inset is a count of empty pixels on one side of one row, so it lies from 0 to the block's width
            guard (top + (bottom ?? [])).allSatisfy({ (0...width).contains($0) }) else { throw RecipeError.badField("blob") }
            rows = blobRows(width, height, letter.first!, top, bottom)
        } else {
            throw RecipeError.badField("part")
        }
        guard let pixels = recipePixels(rows, allowAccessory: false) else {
            // not shown: a broken rule, for the tests; the app shows the stand-in
            throw RecipeError.badField("letter in \(rows)")
        }
        let outline: PixelPart.Outline = switch json["outline"] as? String {
        case "outer": .outer
        case "none": .none
        default: .full
        }
        let group: PixelPart.Group = (json["group"] as? String) == "head" ? .head : .body
        let tag: PixelPart.Tag? = switch json["tag"] as? String {
        case "ear": .ear
        case "tail": .tail
        case "wing": .wing
        default: nil
        }
        var piece = PixelPart(x, y, pixels, outline: outline, shaded: false, lit: false, group: group, tag: tag)
        piece.hair = json["hair"] as? Bool ?? false
        return (json["mirror"] as? Bool ?? false) ? piece.andMirrored : [piece]
    }
}

/// The fixed accessories (the owner's set). Each draws from its own shape; the recipe names only which and where.
enum AccessoryKind: String, CaseIterable {
    case scarf, bandana, bow, hairbow, flower, beanie

    /// Rows of letters for this accessory; `width` is the neck's width where it stretches (scarf, bandana, beanie).
    func rows(width: Int) -> [String] {
        func repeated(_ s: String, _ n: Int) -> String { String(repeating: s, count: max(0, n)) }
        switch self {
        case .scarf:
            let p = repeated("a", width - 14), q = repeated(".", width - 14)
            // not shown: pixel letters
            return [p + "aaaaaaaaaaaaaa", p + "aaaaaaaaAaaAaa", repeated("A", width - 14) + "AAAAAAAAAaaAAA",
                    q + "......aaaAaaa.", q + "......AAA.AAA.", q + ".....aaa..aaa.", q + ".....a.a..AAA.",
                    q + "..........a.a."]
        case .bandana:
            var rows = [repeated("a", width)]
            for i in 0..<5 where width - 2 * i >= 2 {
                rows.append(repeated(".", i) + repeated("a", width - 2 * i - 1) + (i > 0 ? "A" : "a") + repeated(".", i))
            }
            return rows
        case .bow: return ["..aa..", "aa..aa", "aaAAaa", "AA..AA"]
        case .hairbow: return ["aaa..aaa", "aaaAAaaa", "AAa..aAA"]
        case .flower: return ["..aa..", ".aaaa.", "aayyaa", "aayyaA", ".aaaA.", "..AA.."]
        case .beanie:
            return [repeated(".", width / 2 - 1) + "AA" + repeated(".", width / 2 - 1), ".." + repeated("a", width - 4) + "..",
                    // not shown: pixel letters
                    "." + repeated("a", width - 2) + ".", repeated("a", width), repeated("Aa", width / 2)]
        }
    }

    /// Neck pieces go in just before the head, so the chin covers their first row; the rest hang below it.
    var isNeck: Bool { self == .scarf || self == .bandana || self == .bow }

    func piece(rows: [String], at place: AvatarAnimal.Place) throws -> PixelPart {
        // not shown: a broken rule, for the tests; the app shows the stand-in
        guard let pixels = recipePixels(rows, allowAccessory: true) else { throw RecipeError.badField("accessory \(rows)") }
        return PixelPart(place.x, place.y, pixels, shaded: false, lit: false, group: isNeck ? .body : .head)
    }
}
