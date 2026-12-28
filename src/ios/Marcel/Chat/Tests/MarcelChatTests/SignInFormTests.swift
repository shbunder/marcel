import Foundation
import MarcelCore
import XCTest

@testable import MarcelChat

/// The sign-in form: drawn from the fields, sends exactly them, and keeps no value once it has gone.
@MainActor
final class SignInFormTests: XCTestCase {
    private var client: HandConnections!
    private var model: ConnectionsModel!

    override func setUp() async throws {
        client = HandConnections()
        model = ConnectionsModel(client: client)
    }

    private func form(_ connection: Connection) async throws -> SignInForm {
        client.listIs([connection])
        await model.load()
        return try XCTUnwrap(model.form(connection.id))
    }

    private let secret = "s3cret-pa55-for-the-test"

    func testTheFormForAMember() async throws {
        let form = try await form(Sample.vault)

        XCTAssertEqual(form.title, "Sign in to Vault")
        XCTAssertEqual(form.subtitle, "About vault")
        XCTAssertEqual(form.sections, [.init(label: nil, fields: [Sample.username, Sample.password])])
        XCTAssertEqual(form.lock, "Your sign-in goes straight to your family's Marcel at home and is kept locked "
            + "there. The AI never sees it.")
        XCTAssertEqual(form.buttonTitle, "Connect")
        XCTAssertNil(form.linkTitle(Sample.username))
        XCTAssertEqual(form.linkTitle(Sample.password), "Where do I get the app password?")
    }

    func testTheFormForTheOwnerPutsTheFamilyFirst() async throws {
        let form = try await form(Sample.make("mail", .off, fields: [Sample.username, Sample.server, Sample.key]))

        XCTAssertEqual(form.title, "Set up Mail")
        XCTAssertEqual(form.subtitle, "Once, for the whole family")
        XCTAssertEqual(form.sections, [.init(label: "For the whole family", fields: [Sample.server, Sample.key]),
                                       .init(label: "Just for you", fields: [Sample.username])])
        XCTAssertEqual(form.lock, "You give this once, for everyone. It is kept locked at your family's Marcel at "
            + "home. The AI never sees it.")
        XCTAssertEqual(form.buttonTitle, "Set up for the family")
    }

    func testOnlyFamilyFieldsNeedNoSectionLabel() async throws {
        let form = try await form(Sample.make("mail", .off, fields: [Sample.server]))
        XCTAssertEqual(form.sections, [.init(label: nil, fields: [Sample.server])])
    }

    func testTheButtonWaitsUntilEveryFieldHasText() async throws {
        let form = try await form(Sample.vault)

        XCTAssertFalse(form.canSend)
        form.values["username"] = "ben"
        XCTAssertFalse(form.canSend)
        form.values["password"] = "   "
        XCTAssertFalse(form.canSend)
        form.values["password"] = secret
        XCTAssertTrue(form.canSend)
    }

    func testSendingSendsEveryFieldShownAndOnlyThose() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret, "smuggled": "x"]
        client.changeAnswers(.success(Sample.make("vault", .on)))

        await form.send()

        XCTAssertEqual(client.asked.last, .signIn("vault", ["username": "ben", "password": secret]))
    }

    func testASignInThatWorksEmptiesTheFieldsAndShowsItOn() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.success(Sample.make("vault", .on)))

        await form.send()

        XCTAssertEqual(form.values, [:])
        XCTAssertEqual(form.phase, .switchedOn)
        XCTAssertEqual(form.switchedOnTitle, "Vault is on")
        XCTAssertEqual(form.switchedOnLine, "Marcel can use it from now on.")
        XCTAssertEqual(model.connection("vault")?.state, .on)
    }

    func testARefusalShowsTheSentenceEmptiesTheSecretsAndKeepsTheRest() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.failure(.refused("the vault did not accept that")))

        await form.send()

        XCTAssertEqual(form.warning, .init(bold: "The vault did not accept that.",
                                           text: "Check what you filled in and try again."))
        XCTAssertEqual(form.values, ["username": "ben", "password": ""])
        XCTAssertTrue(form.isOutlined(Sample.password))
        XCTAssertFalse(form.isOutlined(Sample.username))
        XCTAssertEqual(form.buttonTitle, "Try again")
        XCTAssertEqual(form.phase, .refused)
    }

    /// The first letter becomes a capital, but a name keeps its own spelling.
    func testARefusalThatStartsWithANameKeepsTheName() async throws {
        let form = try await form(Sample.vault)
        client.changeAnswers(.failure(.refused("iCloud did not accept that password")))
        form.values = ["username": "ben", "password": secret]

        await form.send()

        XCTAssertEqual(form.warning?.bold, "iCloud did not accept that password.")
    }

    func testAnotherRefusalShowsTheAnswersSentence() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.failure(.error("Vault is for adults.")))

        await form.send()

        XCTAssertEqual(form.warning, .init(bold: nil, text: "Vault is for adults."))
        XCTAssertFalse(form.isOutlined(Sample.password))
    }

    func testOutOfReachClearsNothing() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.failure(.outOfReach))

        await form.send()

        XCTAssertEqual(form.warning, .init(bold: nil,
                                           text: "Your family's Marcel at home is out of reach. Try again in a moment."))
        XCTAssertEqual(form.values, ["username": "ben", "password": secret])
        XCTAssertEqual(form.buttonTitle, "Connect")
    }

    func testAPhoneTheBackendNoLongerKnowsSignsOut() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.failure(.signedOut))

        await form.send()

        XCTAssertTrue(model.signedOut)
        XCTAssertEqual(form.values, [:])
    }

    func testNothingIsSentWhileAFieldIsEmpty() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben"]

        await form.send()

        XCTAssertEqual(client.asked, [.list])
    }

    func testWhileSendingTheFieldsAreLocked() async throws {
        let slow = SlowConnections()
        let model = ConnectionsModel(client: slow)
        await model.load()
        let form = try XCTUnwrap(model.form("vault"))
        form.values = ["username": "ben", "password": secret]

        let sending = Task { await form.send() }
        for _ in 0..<1000 where !form.isSending { try await Task.sleep(for: .milliseconds(1)) }

        XCTAssertTrue(form.isSending)
        XCTAssertFalse(form.canSend)
        slow.answer()
        await sending.value
        XCTAssertFalse(form.isSending)
    }

    // MARK: Where a secret could stay behind

    func testNoSecretIsLeftInAnyModelOrStoredSettingAfterSending() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.success(Sample.make("vault", .on)))

        await form.send()

        for (name, thing) in [("form", form as Any), ("list", model as Any), ("page", model.page("vault") as Any)] {
            XCTAssertFalse(Self.holds(thing, secret, ignoring: [client]), "the \(name) still holds the secret")
        }
        let stored = UserDefaults.standard.dictionaryRepresentation().values.map { "\($0)" }
        XCTAssertFalse(stored.contains { $0.contains(secret) }, "a stored setting holds the secret")
    }

    func testNoSecretIsLeftAfterARefusalEither() async throws {
        let form = try await form(Sample.vault)
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.failure(.refused("no")))

        await form.send()

        XCTAssertFalse(Self.holds(form, secret, ignoring: [client]))
    }

    /// The check itself must be able to find a secret that is there.
    func testTheSecretCheckFindsASecretThatIsThere() async throws {
        let form = try await form(Sample.vault)
        form.values = ["password": secret]
        XCTAssertTrue(Self.holds(form, secret, ignoring: [client]))
    }

    func testTheConnectionCodeWritesNothingToALog() throws {
        let sources = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appending(path: "Sources/MarcelChat/Connections")
        let core = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appending(path: "MarcelCore/Sources/MarcelCore")
        let files = try FileManager.default.contentsOfDirectory(at: sources, includingPropertiesForKeys: nil)
            + [core.appending(path: "Connection.swift"), core.appending(path: "ConnectionsClient.swift")]
        XCTAssertGreaterThan(files.count, 3)
        for file in files {
            let text = try String(contentsOf: file, encoding: .utf8)
            for logging in ["print(", "NSLog", "os_log", "Logger(", "dump(", "debugPrint("] {
                XCTAssertFalse(text.contains(logging), "\(file.lastPathComponent) uses \(logging)")
            }
        }
    }

    /// Whether `value`, or anything it holds, is or contains `secret`. Looks through stored properties, the
    /// backing storage of observed ones included.
    /// `ignoring`: the test's stand-in client, which records every request by design.
    static func holds(_ value: Any, _ secret: String, ignoring: [AnyObject] = []) -> Bool {
        var seen = Set(ignoring.map(ObjectIdentifier.init))
        return holds(value, secret, depth: 0, seen: &seen)
    }

    private static func holds(_ value: Any, _ secret: String, depth: Int, seen: inout Set<ObjectIdentifier>) -> Bool {
        if let text = value as? String { return text.contains(secret) }
        if let data = value as? Data { return String(decoding: data, as: UTF8.self).contains(secret) }
        let mirror = Mirror(reflecting: value)
        if mirror.displayStyle == .class {
            guard seen.insert(ObjectIdentifier(value as AnyObject)).inserted else { return false }
        }
        guard depth < 16 else { return false }
        return mirror.children.contains { holds($0.value, secret, depth: depth + 1, seen: &seen) }
    }
}

/// Answers the list at once, and a sign-in only when told.
private final class SlowConnections: ConnectionsClient, @unchecked Sendable {
    private let lock = NSLock()
    private var waiting: CheckedContinuation<Void, Never>?
    /// An answer that came before the sign-in waits: the sign-in goes on at once, never waits for one that has gone.
    private var answered = false

    func answer() {
        let continuation = lock.withLock { () -> CheckedContinuation<Void, Never>? in
            answered = true
            return waiting
        }
        continuation?.resume()
    }

    func connections() async throws -> [Connection] { [Sample.vault] }

    func signIn(_ id: String, values: [String: String]) async throws -> Connection {
        await withCheckedContinuation { continuation in
            let goOn = lock.withLock { () -> Bool in
                if answered { return true }
                waiting = continuation
                return false
            }
            if goOn { continuation.resume() }
        }
        return Sample.make("vault", .on)
    }

    func switchOff(_ id: String, forget: Bool) async throws -> Connection { Sample.vault }

    func change(_ id: String, list: String, _ change: EntryChange) async throws -> Connection { Sample.vault }
}
