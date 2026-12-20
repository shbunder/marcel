import CoreGraphics
import SwiftUI

/// How an avatar stands at one moment. Two poses are equal exactly when their pictures are.
struct AvatarPose: Hashable, Sendable {
    enum Ear: CaseIterable, Sendable { case none, left, right, both }

    var mood = AvatarMood.neutral
    /// Counts beats, so a mark bobs and a mouth talks; 0 in a mood that does not move.
    var beat = 0
    /// 1 when the head sinks a pixel, as it breathes out.
    var sink = 0
    /// -1 in a hop.
    var hop = 0
    /// The ear that is up.
    var ear = Ear.none
    /// 1 when the tail is out, or the wings.
    var tail = 0
    var blinking = false
    /// Where the eyes look: -1, 0 or 1.
    var lookX = 0, lookY = 0

    /// The head moves with the breath and with a hop.
    var headY: Int { sink + hop }
}

/// Draws one avatar in any pose.
struct AvatarArtist: Sendable {
    private let animal: AvatarAnimal
    private let code: String
    private let standIn: Bool
    private let blushes: Bool
    private let light: AvatarPalette
    private let dark: AvatarPalette

    init(look: AvatarLook) {
        code = look.code
        standIn = look.isStandIn
        animal = look.recipe?.animal ?? .standIn
        blushes = animal.blushes || look.temperament.blushes
        light = look.palette
        dark = look.recipe?.dark ?? .standIn
    }

    /// The whole picture, as inks.
    func draw(_ pose: AvatarPose) -> PixelCanvas {
        var canvas = PixelCanvas()
        if standIn {
            drawStandIn(on: &canvas)
            return canvas
        }
        drawBody(pose, on: &canvas)
        if pose.mood.hasLaptop { drawLaptop(pose, on: &canvas) }
        if pose.mood.blushes || blushes {
            for cheek in [animal.face.cheekL, animal.face.cheekR] {
                canvas.stamp(pixels(["pp"]), cheek.x, cheek.y + pose.headY)
            }
        }
        drawEyes(pose, on: &canvas)
        drawBrows(pose, on: &canvas)
        drawMouth(pose, on: &canvas)
        drawMark(pose, on: &canvas)
        return canvas
    }

    /// The picture itself, `PixelCanvas.size` pixels square, for a light or a dark background.
    func image(_ pose: AvatarPose, in scheme: ColorScheme) -> CGImage {
        let palette = scheme == .dark ? dark : light
        var bytes: [UInt8] = []
        bytes.reserveCapacity(PixelCanvas.size * PixelCanvas.size * 4)
        for letter in draw(pose).inks {
            guard letter != empty else {
                bytes += [0, 0, 0, 0]
                continue
            }
            let colour = palette.colour(of: letter)
            let opacity = letter == ink("S") ? AvatarPalette.shadowOpacity : 1
            bytes += [colour.red, colour.green, colour.blue].map { UInt8((Double($0) * opacity).rounded()) }
            bytes.append(UInt8((opacity * 255).rounded()))
        }
        return CGImage(width: PixelCanvas.size, height: PixelCanvas.size, bitsPerComponent: 8, bitsPerPixel: 32,
                       bytesPerRow: PixelCanvas.size * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                       provider: CGDataProvider(data: Data(bytes) as CFData)!, decode: nil, shouldInterpolate: false,
                       intent: .defaultIntent)!
    }

    // MARK: The pieces of a picture

    /// The stand-in: gold all over, and two square eyes with a white corner (the app icon). Nothing moves.
    private func drawStandIn(on canvas: inout PixelCanvas) {
        for y in -8..<(PixelCanvas.size - 8) {
            for x in -5..<(PixelCanvas.size - 5) { canvas.put(x, y, ink("G")) }
        }
        // The app icon's eyes: 8 by 12, with a white square of 4 by 4 at the top right of each.
        let eye = pixels((0..<12).map { $0 < 4 ? "oooowwww" : "oooooooo" })
        canvas.stamp(eye, 1, 7)
        canvas.stamp(eye, 22, 7)
    }

    /// The animal without its face.
    func drawBody(_ pose: AvatarPose, on canvas: inout PixelCanvas) {
        for part in animal.parts {
            var dx = 0
            var dy = switch part.group { case .head: pose.headY; case .body: pose.hop; case .shadow: 0 }
            switch part.tag {
            case .ear where pose.ear == .both || pose.ear == (part.side == .left ? .left : .right): dy -= 1
            case .tail: dx = pose.tail
            case .wing: dx = part.side == .left ? -pose.tail : pose.tail  // a wag, for a bat, is a flap
            default: break
            }
            canvas.draw(part, dx: dx, dy: dy)
        }
    }

    func drawEyes(_ pose: AvatarPose, on canvas: inout PixelCanvas) {
        for (kind, place, isRight) in [(pose.mood.eyes, animal.face.eyeL, false),
                                       (pose.mood.rightEye, animal.face.eyeR, true)] {
            let eyes = pose.blinking && kind.canBlink ? AvatarEyes.blink : kind
            let x = place.x + (eyes.canLook ? pose.lookX : 0)
            let y = place.y + pose.headY + (eyes.canLook ? pose.lookY : 0)
            stampPair(eyes.pixels, x, y, offset: eyes.offset, isRight: isRight && !eyes.sameOnTheRight, on: &canvas)
        }
    }

    private func drawBrows(_ pose: AvatarPose, on canvas: inout PixelCanvas) {
        guard let brows = pose.mood.brows else { return }
        for (place, isRight) in [(animal.face.eyeL, false), (animal.face.eyeR, true)] {
            stampPair(brows.pixels, place.x, place.y + pose.headY, offset: (-1, -brows.above), isRight: isRight,
                      on: &canvas)
        }
    }

    /// Something drawn for the left eye, two pixels wide at (x, y); mirrored around the eye's middle for the right.
    private func stampPair(_ pixels: Pixels, _ x: Int, _ y: Int, offset: (x: Int, y: Int), isRight: Bool,
                           on canvas: inout PixelCanvas) {
        canvas.stamp(isRight ? pixels.mirrored : pixels, isRight ? x + 2 - pixels.width - offset.x : x + offset.x,
                     y + offset.y)
    }

    private func drawMouth(_ pose: AvatarPose, on canvas: inout PixelCanvas) {
        let mouth = pose.mood.mouths[pose.beat % pose.mood.mouths.count]
        var rows = mouth.pixels
        if case .drawn(let wider) = animal.mouth { rows = mouth.pixels(wider: wider) }
        if case .toothy = animal.mouth { rows = mouth.pixels(wider: 3) }
        let x = animal.face.mouth.x - rows.width / 2, y = animal.face.mouth.y + pose.headY
        let line = ink("o"), tooth = ink("w")

        if case .bill(let bill) = animal.mouth {
            if mouth.isOpen {  // the lower half drops and shows red
                canvas.draw(PixelPart(bill.x + 1, bill.y + 3, ["rrrrrrrr", ".aaaaaa."], shaded: false), dy: pose.headY)
            } else {  // a line where the two halves meet
                canvas.stamp(pixels(["AAAAAAAA"]), bill.x + 1, bill.y + 1 + pose.headY)
            }
            return
        }
        canvas.stamp(rows, x, y)
        switch animal.mouth {
        case .toothy:
            // a tooth under every other pixel of the top lip, wherever there is skin or mouth below it
            for column in stride(from: 0, to: rows.width, by: 2) {
                guard let lip = rows.firstIndex(where: { $0[column] == line }),
                      let below = canvas.ink(x + column, y + lip + 1),
                      [ink("b"), ink("d"), ink("l"), ink("r")].contains(below)
                else { continue }
                canvas.put(x + column, y + lip + 1, tooth)
            }
        case .fangs where rows[0][1] == line && rows[1][1] == empty:
            canvas.put(x + 1, y + 1, tooth)
            canvas.put(x + rows.width - 2, y + 1, tooth)
        case .buckTeeth where mouth == .smile || mouth == .flat:
            canvas.stamp(pixels(["ww"]), animal.face.mouth.x - 1, y + rows.count)
        default: break
        }
    }

    /// A laptop on the lap, lid towards us with a heart on it; paws type over the top edge, in turn.
    private func drawLaptop(_ pose: AvatarPose, on canvas: inout PixelCanvas) {
        let dy = pose.hop + animal.laptopDrop
        canvas.draw(PixelPart(8, 27, AvatarAnimal.blob(16, 2, "A")), dy: dy)
        canvas.draw(PixelPart(9, 21, AvatarAnimal.blob(14, 7, "a")), dy: dy)
        canvas.stamp(pixels(["c..c", "cccc", ".cc."]), 14, 23 + dy)
        canvas.put(19, 26 + dy, pose.beat % 4 == 0 ? ink("A") : ink("c"))  // a small lamp, blinking
        guard let paws = animal.paws else { return }
        let typing = pose.beat / 2 % 2
        let paw = Pixels(repeating: [Ink](repeating: paws, count: 3), count: 2)
        canvas.draw(PixelPart(10, 20 - typing, paw), dy: dy)
        canvas.draw(PixelPart(19, 19 + typing, paw), dy: dy)
    }

    /// Marks float on the left of the head: what Marcel says is on the right.
    private func drawMark(_ pose: AvatarPose, on canvas: inout PixelCanvas) {
        guard let mark = pose.mood.mark else { return }
        let (pixels, dy) = mark.drawing(beat: pose.beat)
        if mark == .sweat {
            let x = PixelCanvas.box - (animal.face.cheekR.x + 2) - pixels.width
            canvas.float(pixels, x, animal.face.eyeR.y - 5 + pose.headY + dy)
        } else {
            let spot = spot(for: mark)
            canvas.float(pixels, spot.x, spot.y + dy)
        }
    }

    // MARK: Where a mark floats

    /// Worked out once for every ready-made animal and mark, so a mark never jumps.
    private static let spots: [String: [AvatarMark: AvatarAnimal.Place]] = {
        var spots: [String: [AvatarMark: AvatarAnimal.Place]] = [:]
        for look in AvatarLook.readyMade.joined() {
            let artist = AvatarArtist(look: look)
            spots[look.code] = Dictionary(uniqueKeysWithValues: AvatarMark.allCases.map { ($0, artist.findSpot(for: $0)) })
        }
        return spots
    }()

    func spot(for mark: AvatarMark) -> AvatarAnimal.Place { Self.spots[code]?[mark] ?? findSpot(for: mark) }

    /// The free place nearest the mark's usual one that stays clear of the animal, ears up and mid-hop included.
    private func findSpot(for mark: AvatarMark) -> AvatarAnimal.Place {
        let shapes = [0, 2, 4, 6].map { mark.drawing(beat: $0).pixels }
        let width = shapes.map(\.width).max()!, height = shapes.map(\.count).max()!
        let usual = AvatarAnimal.Place(26 - min(25, animal.face.mark.x - 3), animal.face.mark.y + 1)
        let animals = [AvatarPose(hop: -1, ear: .both), AvatarPose(sink: 1)].map { pose in
            var canvas = PixelCanvas()
            drawBody(pose, on: &canvas)
            return canvas
        }
        /// How many pixels of the animal the mark, its outline and its bob would touch; nil outside the canvas.
        func crowd(_ place: AvatarAnimal.Place) -> Int? {
            var taken = 0
            for y in (place.y - 2)...(place.y + height) {
                for x in (place.x - 1)...(place.x + width) {
                    guard animals[0].ink(x, y) != nil else { return nil }
                    taken += animals.filter { $0.isTaken(x, y) }.count
                }
            }
            return taken
        }
        let steps = (0...16).flatMap { down in (0...30).map { across in (x: 20 - across, y: 4 - down) } }
        let nearestFirst = steps.enumerated().sorted { a, b in
            let (far, near) = (a.element.x * a.element.x + a.element.y * a.element.y,
                               b.element.x * b.element.x + b.element.y * b.element.y)
            return (far, a.offset) < (near, b.offset)
        }
        var best = usual, least = Int.max
        for (_, step) in nearestFirst {
            let place = AvatarAnimal.Place(usual.x + step.x, usual.y + step.y)
            guard let taken = crowd(place), taken < least else { continue }
            (best, least) = (place, taken)
            if taken == 0 { break }
        }
        return best
    }
}
