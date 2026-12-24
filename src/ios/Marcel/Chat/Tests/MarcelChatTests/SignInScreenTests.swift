import MarcelCore
import SwiftUI
import XCTest

@testable import MarcelChat

/// Signing in through the real screens, in a window, tapped and typed as a member does (MAR-97). The picture tests draw
/// only what is in the form, so they cannot see that its screen opens empty.
///
/// No failure here prints what was typed.
@MainActor
final class SignInScreenTests: XCTestCase {
    private let client = HandConnections()
    /// How often the way back to the conversation was taken.
    private var closed = 0
    private let secret = "s3cret-pa55-for-the-test"

    private static let off = Sample.vault
    private static let stopped = Sample.make("vault", .stopped, stopped: .init(at: .now, reason: "it was refused"))

    /// Opens Connections at `route`, with `connection` in the list.
    private func open(_ connection: Connection, at route: ConnectionRoute) async {
        client.listIs([connection])
        let model = ConnectionsModel(client: client)
        await model.load()
        _ = VoiceOverTree.elements(of: ConnectionsScreen(model: model, path: [route],
                                                         close: { self.closed += 1 }))
    }

    /// Waits until `done`; after 5 seconds it fails and says what was on screen instead.
    private func wait(for what: String, file: StaticString = #filePath, line: UInt = #line,
                      until done: () -> Bool) async throws {
        for _ in 0..<50 {
            if done() { return }
            try await Task.sleep(for: .milliseconds(100))
        }
        XCTFail("No \(what). On screen: \(VoiceOverTree.onScreen().map(\.label)), "
            + "\(VoiceOverTree.textFields().count) text fields", file: file, line: line)
        throw CancellationError()
    }

    private func see(_ name: String, file: StaticString = #filePath, line: UInt = #line) async throws {
        try await wait(for: "\"\(name)\"", file: file, line: line) {
            VoiceOverTree.onScreen().contains { $0.label == name }
        }
    }

    private func tap(_ name: String, file: StaticString = #filePath, line: UInt = #line) async throws {
        try await see(name, file: file, line: line)
        try await wait(for: "\"\(name)\" that can be tapped", file: file, line: line) {
            VoiceOverTree.onScreen().contains { $0.label == name && !$0.traits.contains(.notEnabled) }
        }
        let button = VoiceOverTree.onScreen().first { $0.label == name }
        XCTAssertEqual(button?.activate(), true, "\"\(name)\" does nothing", file: file, line: line)
    }

    private func type(_ text: String, in field: UITextField) {
        field.text = text
        // Without an app around the test there is no keyboard to say so.
        for target in field.allTargets {
            for action in field.actions(forTarget: target, forControlEvent: .editingChanged) ?? [] {
                (target as? NSObject)?.perform(Selector(action), with: field)
            }
        }
    }

    /// The form's two fields: the username, then the password, which shows dots.
    private func fields(file: StaticString = #filePath, line: UInt = #line) async throws -> [UITextField] {
        try await wait(for: "form with two fields", file: file, line: line) { VoiceOverTree.textFields().count == 2 }
        let fields = VoiceOverTree.textFields()
        XCTAssertEqual(fields.map(\.isSecureTextEntry), [false, true], file: file, line: line)
        return fields
    }

    func testSwitchOnAndSignInOpensTheForm() async throws {
        await open(Self.off, at: .connection("vault"))
        try await tap("Switch on and sign in")
        _ = try await fields()
        try await see("Connect")
        XCTAssertFalse(VoiceOverTree.showsNavigationBar(), "iOS's own bar shows over the form")

        try await tap("Back")
        try await see("Switch on and sign in")
        XCTAssertEqual(closed, 0)
    }

    func testSignInAgainOnAStoppedConnectionOpensTheForm() async throws {
        await open(Self.stopped, at: .connection("vault"))
        try await tap("Sign in again")
        _ = try await fields()
        try await see("Connect")
    }

    /// "Sign in" on a stopped connection's row in the list goes straight to the form.
    func testSignInFromTheListOpensTheForm() async throws {
        let model = ConnectionsModel(client: client)
        client.listIs([Self.stopped])
        await model.load()
        let row = try XCTUnwrap(model.groups.first?.rows.first)
        var opened: [ConnectionRoute] = []
        // The row by itself: what is inside the list's scroll view cannot be tapped here.
        let found = VoiceOverTree.elements(of: ConnectionRowView(row: row) { opened.append($0) })
        XCTAssertEqual(found.first { $0.label == "Sign in to Vault" }?.activate(), true)
        XCTAssertEqual(opened, [.form("vault")])

        await open(Self.stopped, at: .form("vault"))
        _ = try await fields()
        try await see("Connect")
    }

    func testAFormForAConnectionThatIsGoneHasAWayBack() async throws {
        await open(Self.off, at: .form("gone"))
        try await see("Back")
        XCTAssertFalse(VoiceOverTree.showsNavigationBar(), "the way back is iOS's own, not the app's")
    }

    /// The form stays through a refusal, and gives way to "Vault is on" when the sign-in works.
    func testARefusalAndThenTheRightPasswordEndWithVaultIsOn() async throws {
        await open(Self.off, at: .form("vault"))
        client.changeAnswers(.failure(.refused("the vault did not accept that password")))
        let typed = try await fields()
        type("ben", in: typed[0])
        type("wrong", in: typed[1])
        try await tap("Connect")

        try await see("Try again")
        let left = try await fields()
        XCTAssertEqual(left[0].text, "ben")
        XCTAssertTrue(left[1].text?.isEmpty ?? true, "the refused password is still in its field")

        client.changeAnswers(.success(Sample.make("vault", .on)))
        type(secret, in: left[1])
        try await tap("Try again")

        try await see("Vault is on")
        try await tap("Back to the conversation")
        XCTAssertEqual(closed, 1)
        XCTAssertTrue(client.asked.last == .signIn("vault", ["username": "ben", "password": secret]),
                      "the last request is not the sign-in as typed")
    }

    func testTheRefusalIsOnTheForm() async throws {
        client.listIs([Self.off])
        let model = ConnectionsModel(client: client)
        await model.load()
        let form = try XCTUnwrap(model.form("vault"))
        form.values = ["username": "ben", "password": "wrong"]
        client.changeAnswers(.failure(.refused("the vault did not accept that password")))
        await form.send()

        let found = VoiceOverTree.elements(of: SignInFormContent(form: form))
        XCTAssertTrue(found.contains { $0.label.contains("The vault did not accept that password.") }, "\(found.map(\.label))")
    }
}
