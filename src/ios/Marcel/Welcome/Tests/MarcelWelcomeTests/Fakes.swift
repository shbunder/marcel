import Foundation

@testable import MarcelWelcome

/// Face ID that answers as told, and counts how often it was asked.
final class FakeAuthenticator: Authenticator, @unchecked Sendable {
    var available = true
    var answer = true
    private(set) var asked = 0
    func canAuthenticate() -> Bool { available }
    func authenticate(reason: String) async -> Bool {
        asked += 1
        return answer
    }
}

/// A clock the test moves by hand, in seconds.
final class FakeClock: @unchecked Sendable {
    var now: TimeInterval = 1_000
    func advance(minutes: Double) { now += minutes * 60 }
}
