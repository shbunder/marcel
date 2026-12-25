import AvatarKit
import PixelKit
import Foundation
import SwiftUI
import UIKit
import XCTest

@testable import MarcelWelcome

@MainActor
final class WelcomeTests: XCTestCase {
    private var defaults: UserDefaults!

    override func setUp() async throws {
        defaults = UserDefaults(suiteName: "welcome-\(UUID().uuidString)")
    }

    // MARK: The lock

    private func lock(_ face: FakeAuthenticator, _ clock: FakeClock) -> AppLock {
        AppLock(authenticator: face, now: { clock.now }, defaults: defaults)
    }

    func testTheLockIsOnByDefaultAndFaceIDOpensIt() async {
        let face = FakeAuthenticator()
        let lock = lock(face, FakeClock())
        XCTAssertTrue(lock.enabled)
        XCTAssertTrue(lock.locked, "asked at launch")
        face.answer = false
        await lock.unlock()
        XCTAssertTrue(lock.locked)
        XCTAssertEqual(lock.problem, "Not unlocked. Try again.")
        face.answer = true
        await lock.unlock()
        XCTAssertFalse(lock.locked)
        XCTAssertNil(lock.problem)
    }

    func testItLocksAfterFiveMinutesAwayNotAfterFour() async {
        let face = FakeAuthenticator()
        let clock = FakeClock()
        let lock = lock(face, clock)
        await lock.unlock()

        lock.wentAway()
        clock.advance(minutes: 4)
        lock.cameBack()
        XCTAssertFalse(lock.locked, "four minutes: still open")

        lock.wentAway()
        clock.advance(minutes: 4.99)
        lock.cameBack()
        XCTAssertFalse(lock.locked, "just under five: still open")

        lock.wentAway()
        clock.advance(minutes: 5)
        lock.cameBack()
        XCTAssertTrue(lock.locked, "five minutes: locked")
    }

    func testTurnedOffOrWithoutAPasscodeItNeverLocks() async {
        let clock = FakeClock()
        let face = FakeAuthenticator()
        let off = lock(face, clock)
        off.enabled = false
        XCTAssertFalse(off.locked, "turning it off opens it")
        off.wentAway()
        clock.advance(minutes: 30)
        off.cameBack()
        XCTAssertFalse(off.locked)
        XCTAssertFalse(lock(face, clock).locked, "and it stays off next launch")

        defaults.removeObject(forKey: AppLock.enabledKey)
        let noPasscode = FakeAuthenticator()
        noPasscode.available = false
        XCTAssertFalse(lock(noPasscode, clock).locked, "a phone with no passcode has nothing to lock with")
    }

    // MARK: What covers the app

    func testTheLockCoversTheAppOnlyWhilePairedAndAPlainCoverHidesItFromTheAppSwitcher() {
        XCTAssertEqual(LockCover.of(locked: true, paired: true, phase: .active), .lock)
        XCTAssertEqual(LockCover.of(locked: true, paired: true, phase: .background), .lock)
        XCTAssertEqual(LockCover.of(locked: false, paired: true, phase: .active), .none)
        XCTAssertEqual(LockCover.of(locked: false, paired: true, phase: .inactive), .privacy, "the app switcher")
        XCTAssertEqual(LockCover.of(locked: false, paired: true, phase: .background), .privacy)
        XCTAssertEqual(LockCover.of(locked: true, paired: false, phase: .active), .none, "welcome has nothing to hide")
    }

    /// The lock is a window above the app's own, so a sheet the app shows cannot cover it.
    func testTheLockIsAWindowAboveEverySheet() {
        let lock = lock(FakeAuthenticator(), FakeClock())
        let windows = LockWindow()
        windows.show(.lock, lock: lock)
        let window = windows.window
        XCTAssertNotNil(window)
        XCTAssertEqual(window?.isHidden, false)
        XCTAssertGreaterThan(window?.windowLevel.rawValue ?? 0, UIWindow.Level.alert.rawValue,
                             "above the app's window and every sheet in it")
        XCTAssertEqual(window?.accessibilityViewIsModal, true, "VoiceOver stays in the lock")
        windows.show(.none, lock: lock)
        XCTAssertNil(windows.window)
        XCTAssertEqual(window?.isHidden, true, "gone once unlocked")
    }

    /// The lock and the app switcher's cover show the member's own avatar. Their window does not inherit it.
    func testTheCoversShowTheMembersOwnAvatar() throws {
        let lock = lock(FakeAuthenticator(), FakeClock())
        let frog = try XCTUnwrap(AvatarLook(code: "frog")), standIn = AvatarLook.standIn
        // The frog's green as it is drawn (its recipe's main colour, #6dbf5b), not the bubble's computed one.
        let drawn: (UInt8, UInt8, UInt8) = (0x6d, 0xbf, 0x5b)
        // The button's colour, from neither avatar.
        let look = MemberLook(main: PixelColor(0x123456), second: PixelColor(0x9A37C8))
        for cover in [LockCover.lock, .privacy] {
            let windows = LockWindow()
            windows.show(cover, lock: lock, avatar: frog, look: look)
            let window = try XCTUnwrap(windows.window)
            // The avatar is drawn a moment after the window shows.
            for _ in 0..<50 where !shows(drawn, in: window) {
                RunLoop.main.run(until: Date(timeIntervalSinceNow: 0.05))
            }
            XCTAssertTrue(shows(drawn, in: window), "\(cover)")
            XCTAssertFalse(shows(standIn.main, in: window), "\(cover)")
            if cover == .lock { XCTAssertTrue(shows((0x9A, 0x37, 0xC8), in: window), "the Unlock button") }
            windows.show(.none, lock: lock, avatar: frog, look: look)
        }
    }

    private func shows(_ colour: AvatarColour, in window: UIWindow) -> Bool {
        shows((colour.red, colour.green, colour.blue), in: window)
    }

    private func shows(_ colour: (UInt8, UInt8, UInt8), in window: UIWindow) -> Bool {
        let format = UIGraphicsImageRendererFormat()
        format.preferredRange = .standard
        format.scale = 1
        let image = UIGraphicsImageRenderer(bounds: window.bounds, format: format).image {
            window.layer.render(in: $0.cgContext)
        }
        guard let image = image.cgImage else { return false }
        let bytes = Snapshot.rgba(image)
        return stride(from: 0, to: bytes.count, by: 4).contains { at in
            zip(bytes[at..<(at + 3)], [colour.0, colour.1, colour.2]).allSatisfy { abs(Int($0) - Int($1)) <= 2 }
        }
    }

    func testNoLockStraightAfterSigningIn() async {
        let lock = lock(FakeAuthenticator(), FakeClock())
        XCTAssertTrue(lock.locked)
        lock.signedIn()
        XCTAssertFalse(lock.locked)
    }
}
