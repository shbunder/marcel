import PixelKit
import SwiftUI
import UIKit

/// The eyes of the start page while they live: they blink, glance aside, follow a finger and smile (MAR-371).
@MainActor @Observable
final class StartEyes {
    typealias Pause = (Duration) async throws -> Void

    private(set) var eyes = LogoEyes()
    /// How many of the logo's pixels the gold is high. The eyes stay inside it.
    var rows = 10.0 { didSet { if !touched { rest() } } }
    /// At rest they look at you, or down at the camera or the link field.
    var looksDown = false { didSet { rest() } }
    private var touched = false
    /// While they smile they look at you, whatever a finger does. A blink only moves the lids, and a smile takes over from it.
    private var smiling = false
    /// Which blink or smile has the lids: the last one started.
    private var turn = 0

    /// Looks at a point, measured from the middle of the gold, on a page of this width.
    func look(at point: CGPoint, width: CGFloat) {
        touched = true
        guard !smiling, width > 0 else { return }
        func toward(_ distance: CGFloat, over length: CGFloat, atMost most: Double) -> Double {
            Self.half(min(max(distance / length * 4, -most), most))
        }
        gaze(toward(point.x, over: width, atMost: 2), toward(point.y, over: width * 2, atMost: down))
    }

    /// The finger is gone.
    func rest() {
        touched = false
        if !smiling { gaze(0, looksDown ? min(1.5, down) : 0) }
    }

    func blink(_ pause: Pause) async {
        guard !smiling else { return }
        await show([(.half, 50), (.shut, 90), (.half, 50)], pause)
    }

    func smile(_ pause: Pause) async {
        guard !smiling else { return }
        smiling = true
        gaze(0, 0)
        await show([(.smile, 900)], pause)
        smiling = false
        if !touched { rest() }
    }

    /// What they do by themselves, until the page goes away: `pause` then throws. `chance` is a number from 0 to 1.
    func live(chance: () -> Double = { .random(in: 0...1) }, _ pause: Pause) async {
        do {
            while true {
                try await pause(.seconds(2.6 + 2.6 * chance()))
                if touched || smiling || chance() > 0.3 {
                    await blink(pause)
                } else {
                    gaze([-1.5, -1, 1, 1.5].randomElement()!, eyes.y)
                    try await pause(.seconds(1.1))
                    if !touched { rest() }
                }
                try Task.checkCancellation()
            }
        } catch { rest() }
    }

    static func movesByItself(reduceMotion: Bool, still: Bool) -> Bool { !reduceMotion && !still }

    /// How far down or up they can look and stay half a pixel inside the gold.
    private var down: Double { min(2, max(0, (((rows - LogoEyes.high) / 2 - 0.5) * 2).rounded(.down) / 2)) }

    private static func half(_ value: Double) -> Double { (value * 2).rounded() / 2 }

    private func gaze(_ x: Double, _ y: Double) { (eyes.x, eyes.y) = (x, y) }

    /// Shows each moment for so many milliseconds, then open eyes again, also when it is stopped halfway; until another
    /// one takes over.
    private func show(_ moments: [(LogoEyes.Lids, Int)], _ pause: Pause) async {
        turn += 1
        let mine = turn
        defer { if turn == mine { eyes.lids = .open } }
        for (lids, time) in moments where turn == mine {
            eyes.lids = lids
            do { try await pause(.milliseconds(time)) } catch { return }
        }
    }
}

/// The top of the start page: the logo as wide as the screen, its gold running up behind the clock.
struct StartFace: View {
    var face: StartEyes
    /// How high the gold is, as a share of its width.
    var share: Double

    @Environment(\.displayScale) private var scale

    /// The app icon's colours.
    static let gold = PixelColor(0xEBC141)
    static let brown = PixelColor(0x372108)

    static func share(_ step: WelcomeFlow.Step, largeText: Bool) -> Double {
        if largeText { return 0.45 }
        return step == .choose ? 0.9 : 0.62
    }

    var body: some View {
        Canvas { context, size in
            // Half a pixel of the logo is a whole number of the screen's, so every edge is sharp.
            let pixel = (size.width / LogoEyes.across * scale / 2).rounded() * 2 / scale
            func onScreen(_ value: CGFloat) -> CGFloat { (value * scale).rounded() / scale }
            let middle = CGPoint(x: onScreen(size.width / 2), y: onScreen(size.height / 2))
            for block in face.eyes.blocks {
                let box = CGRect(x: middle.x + block.x * pixel, y: middle.y + block.y * pixel,
                                 width: block.width * pixel, height: block.height * pixel)
                context.fill(Path(box), with: .color(block.glint ? .white : Self.brown.color))
            }
        }
        .aspectRatio(1 / share, contentMode: .fit)
        // Its own height, also when the page is stretched to the screen's.
        .fixedSize(horizontal: false, vertical: true)
        // Much higher than the page: it fills the room behind the clock, and shows when the page is pulled down.
        .background(alignment: .bottom) {
            UnevenRoundedRectangle(bottomLeadingRadius: 44, bottomTrailingRadius: 44, style: .continuous)
                .fill(Self.gold.color)
                .frame(height: 1500)
        }
        .contentShape(Rectangle())
        .accessibilityHidden(true)
        .onChange(of: share, initial: true) { _, share in face.rows = share * LogoEyes.across }
    }
}

/// Tells where a finger is, in the window, and nil when it is gone. It never takes the touch: what is under the finger
/// works as always, and the page still scrolls.
struct FingerWatcher: UIGestureRecognizerRepresentable {
    var moved: (CGPoint?) -> Void

    func makeUIGestureRecognizer(context: Context) -> Recognizer { Recognizer() }
    func updateUIGestureRecognizer(_ recognizer: Recognizer, context: Context) { recognizer.moved = moved }

    final class Recognizer: UIGestureRecognizer {
        var moved: (CGPoint?) -> Void = { _ in }

        override init(target: Any?, action: Selector?) {
            super.init(target: target, action: action)
            cancelsTouchesInView = false
            delaysTouchesEnded = false
        }

        convenience init() { self.init(target: nil, action: nil) }

        override func canBePrevented(by other: UIGestureRecognizer) -> Bool { false }
        override func canPrevent(_ other: UIGestureRecognizer) -> Bool { false }
        override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent) { moved(touches.first?.location(in: nil)) }
        override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent) { moved(touches.first?.location(in: nil)) }
        override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent) { end() }
        override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent) { end() }

        private func end() {
            moved(nil)
            state = .failed
        }
    }
}
