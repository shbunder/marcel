import MarcelCore
import SwiftUI
import UIKit
import XCTest

@testable import MarcelChat

/// While a sign-in is being sent, the fields are locked, so a member cannot change what is on its way (MAR-127 review).
/// Nothing else checks this: the picture tests draw the form in its editing state only.
@MainActor
final class SignInSendingLockTests: XCTestCase {
    private var window: UIWindow?

    override func tearDown() async throws {
        window?.isHidden = true
        window = nil
    }

    /// A client whose sign-in waits until the test lets it finish, so the form stays in its sending state.
    private final class HeldSignIn: ConnectionsClient, @unchecked Sendable {
        let hand = HandConnections()
        private let lock = NSLock()
        private var release: CheckedContinuation<Void, Never>?

        func connections() async throws -> [Connection] { try await hand.connections() }

        func signIn(_ id: String, values: [String: String]) async throws -> Connection {
            await withCheckedContinuation { continuation in
                lock.withLock { release = continuation }
            }
            return try await hand.signIn(id, values: values)
        }

        func switchOff(_ id: String, forget: Bool) async throws -> Connection {
            try await hand.switchOff(id, forget: forget)
        }

        func change(_ id: String, list: String, _ change: EntryChange) async throws -> Connection {
            try await hand.change(id, list: list, change)
        }

        /// Lets the held sign-in finish, if one is waiting.
        func letItFinish() {
            let continuation = lock.withLock { () -> CheckedContinuation<Void, Never>? in
                defer { release = nil }
                return release
            }
            continuation?.resume()
        }
    }

    func testTheFieldsAreLockedWhileTheFormIsSending() async throws {
        let client = HeldSignIn()
        client.hand.listIs([Sample.vault])
        client.hand.changeAnswers(.success(Sample.make("vault", .on)))
        let model = ConnectionsModel(client: client)
        await model.load()
        let form = try XCTUnwrap(model.form("vault"))
        form.values = ["username": "ben", "password": "secret"]

        let sending = Task { await form.send() }
        for _ in 0..<50 where !form.isSending {
            try await Task.sleep(for: .milliseconds(100))
        }
        XCTAssertTrue(form.isSending, "the sign-in never started")

        let host = UIHostingController(rootView: SignInFormContent(form: form))
        let window = UIWindow(frame: CGRect(x: 0, y: 0, width: 390, height: 800))
        window.rootViewController = host
        window.makeKeyAndVisible()
        self.window = window
        host.view.layoutIfNeeded()
        try await Task.sleep(for: .milliseconds(300))

        func fields(_ view: UIView) -> [UITextField] {
            ((view as? UITextField).map { [$0] } ?? []) + view.subviews.flatMap(fields)
        }
        let found = fields(host.view)
        XCTAssertEqual(found.count, 2, "the form should show its two fields")
        for field in found {
            XCTAssertFalse(field.isEnabled, "a field can still be changed while the sign-in is sent")
        }

        client.letItFinish()
        await sending.value
    }
}
