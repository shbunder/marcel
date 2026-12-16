#if canImport(UIKit)
import SwiftUI
import UIKit
import XCTest
@testable import AvatarKit

/// The view in a real window: it moves, and follows its state, its look, its taps and dark mode.
@MainActor
final class LivingAvatarScreenTests: XCTestCase {
    private let duck = AvatarLook(code: "duck-0000-0jeq")!
    private let bat = AvatarLook(code: "bat-0000-0jeq")!
    private var window: UIWindow!
    private var host: UIHostingController<AnyView>!

    override func tearDown() async throws { window = nil }

    func testItMoves() {
        show(duck, .working(1))
        var seen: Set<[UInt8]> = []
        wait(upTo: 3) { seen.insert(self.screen()); return seen.count > 2 }
        XCTAssertGreaterThan(seen.count, 2, "the paws and the lamp did not move")
    }

    func testItFollowsItsState() {
        show(duck, .idle)
        XCTAssertFalse(shows(duck, [.working], within: 0.5))
        show(duck, .working(1))
        XCTAssertTrue(shows(duck, [.working], within: 3))
    }

    func testItFollowsItsLook() {
        show(duck, .working(1))
        show(bat, .working(1))
        XCTAssertTrue(shows(bat, [.working], within: 3))
    }

    func testItReactsToATap() {
        show(duck, .working(1))
        show(duck, .working(1), taps: 1)
        XCTAssertTrue(shows(duck, [.happy, .laughing, .love, .wink, .excited], within: 1.4))
    }

    func testItFollowsDarkMode() {
        show(duck, .working(1), scheme: .dark)
        XCTAssertTrue(shows(duck, [.working], within: 3, scheme: .dark))
    }

    // MARK: -

    /// Shows the avatar at one point per avatar pixel, so nothing is scaled, or changes the one on screen.
    private func show(_ look: AvatarLook, _ state: AvatarState, taps: Int = 0, scheme: ColorScheme = .light) {
        let view = AnyView(LivingAvatarView(look: look, state: state, box: 42, taps: taps)
            .environment(\.scenePhase, .active).environment(\.displayScale, 1).environment(\.colorScheme, scheme))
        if host != nil, window != nil {
            host.rootView = view
        } else {
            host = UIHostingController(rootView: view)
            host.view.backgroundColor = .clear
            host.safeAreaRegions = []  // a window this small has no room for the top bar
            window = UIWindow(frame: CGRect(x: 0, y: 0, width: 42, height: 42))
            window.rootViewController = host
            window.makeKeyAndVisible()
        }
        host.view.layoutIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.1))
    }

    /// What the window shows.
    private func screen() -> [UInt8] {
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = false
        let picture = UIGraphicsImageRenderer(size: CGSize(width: 42, height: 42), format: format).image { context in
            host.view.layer.render(in: context.cgContext)
        }
        return pixels(picture.cgImage!)
    }

    private func shows(_ look: AvatarLook, _ moods: [AvatarMood], within seconds: Double,
                       scheme: ColorScheme = .light) -> Bool {
        var pictures: [[UInt8]] = []
        for mood in moods { for beat in 0..<8 { for sink in [0, 1] { for hop in [0, -1] { for blinking in [false, true] {
            let pose = AvatarPose(mood: mood, beat: beat, sink: sink, hop: hop, blinking: blinking)
            pictures.append(pixels(AvatarArtist(look: look).image(pose, in: scheme)))
        } } } } }
        return wait(upTo: seconds) {
            let screen = self.screen()
            return pictures.contains { zip($0, screen).allSatisfy { abs(Int($0) - Int($1)) <= 2 } }
        }
    }

    @discardableResult
    private func wait(upTo seconds: Double, until done: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if done() { return true }
            RunLoop.main.run(until: Date().addingTimeInterval(0.03))
        }
        return false
    }
}
#endif
