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

    func testNoLockStraightAfterSigningIn() async {
        let lock = lock(FakeAuthenticator(), FakeClock())
        XCTAssertTrue(lock.locked)
        lock.signedIn()
        XCTAssertFalse(lock.locked)
    }
}
