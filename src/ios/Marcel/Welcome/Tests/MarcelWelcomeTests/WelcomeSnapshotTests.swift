import SwiftUI
import XCTest

@testable import MarcelWelcome

@MainActor
final class WelcomeSnapshotTests: XCTestCase {
    func testTheWelcomeScreen() {
        Snapshot.assert(WelcomeView { _ in }.environment(\.welcomeStill, true), named: "Welcome", padding: 0)
    }

    func testTheLock() {
        let lock = AppLock(authenticator: FakeAuthenticator(), now: { 0 },
                           defaults: UserDefaults(suiteName: "welcome-lock-snapshot")!)
        Snapshot.assert(LockView(lock: lock).frame(height: 600).environment(\.welcomeStill, true), named: "Locked",
                        padding: 0)
    }
}
