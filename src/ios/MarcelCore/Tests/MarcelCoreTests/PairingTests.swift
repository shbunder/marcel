import Foundation
import XCTest

@testable import MarcelCore

/// Pairing: a link is traded for an app token, the token goes to the token store (the Keychain in the app) and the
/// backend's address to UserDefaults, and the phone stays paired across launches.
final class PairingTests: XCTestCase {
    private var defaults: UserDefaults!
    private var suite: String!

    override func setUp() {
        suite = "marcel.tests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
    }

    private func defaultsMention(_ secret: String) -> Bool {
        defaults.dictionaryRepresentation().values.contains { value in
            if let text = value as? String { return text.contains(secret) }
            if let data = value as? Data { return String(decoding: data, as: UTF8.self).contains(secret) }
            return String(describing: value).contains(secret)
        }
    }

    func testAFreshPhoneIsNotPaired() {
        let pairing = Pairing(service: FakePairingService(), tokens: MemoryTokens(),
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))
        XCTAssertNil(pairing.backend)
    }

    func testPairingTradesTheLinksCodeForATokenAndRemembersTheBackend() async throws {
        let service = FakePairingService(token: "app_secret_token")
        let tokens = MemoryTokens()
        let pairing = Pairing(service: service, tokens: tokens,
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))

        let backend = try await pairing.pair("https://marcel.example.org/pair#the-code")

        XCTAssertEqual(backend.address.absoluteString, "https://marcel.example.org")
        XCTAssertEqual(pairing.backend, backend)
        XCTAssertEqual(service.asked.map(\.code), ["the-code"])
        XCTAssertEqual(tokens.value, "app_secret_token")
    }

    func testTheTokenNeverGoesToUserDefaults() async throws {
        let pairing = Pairing(service: FakePairingService(token: "app_secret_token"), tokens: MemoryTokens(),
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))
        _ = try await pairing.pair("https://marcel.example.org/pair#the-code")

        XCTAssertNotNil(defaults.data(forKey: UserDefaultsPairedBackendStore.key), "the address is remembered")
        XCTAssertFalse(defaultsMention("app_secret_token"), "the token leaked into UserDefaults")
        XCTAssertFalse(defaultsMention("the-code"), "the one-time code was kept")
    }

    func testAPairedPhoneStaysPairedAcrossLaunches() async throws {
        let tokens = MemoryTokens()
        let first = Pairing(service: FakePairingService(), tokens: tokens,
                            backends: UserDefaultsPairedBackendStore(defaults: defaults))
        _ = try await first.pair("https://marcel.example.org/pair#the-code")

        let relaunched = Pairing(service: FakePairingService(), tokens: tokens,
                                 backends: UserDefaultsPairedBackendStore(defaults: defaults))

        XCTAssertEqual(relaunched.backend?.address.absoluteString, "https://marcel.example.org")
    }

    func testAnAddressWithoutItsTokenIsNotPaired() async throws {
        // A restored backup brings UserDefaults back but not this device's Keychain.
        let first = Pairing(service: FakePairingService(), tokens: MemoryTokens(),
                            backends: UserDefaultsPairedBackendStore(defaults: defaults))
        _ = try await first.pair("https://marcel.example.org/pair#the-code")

        let restored = Pairing(service: FakePairingService(), tokens: MemoryTokens(),
                               backends: UserDefaultsPairedBackendStore(defaults: defaults))

        XCTAssertNil(restored.backend)
    }

    func testATextThatIsNotAPairingLinkIsRefusedBeforeAnythingIsAsked() async {
        let service = FakePairingService()
        let tokens = MemoryTokens()
        let pairing = Pairing(service: service, tokens: tokens,
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))

        do {
            _ = try await pairing.pair("marcel://pair?code=abc")
            XCTFail("should have been refused")
        } catch {
            XCTAssertEqual(error as? PairingLinkError, .notAPairingLink)
        }
        XCTAssertTrue(service.asked.isEmpty)
        XCTAssertNil(tokens.value)
        XCTAssertNil(pairing.backend)
    }

    func testARefusedCodeLeavesThePhoneUnpaired() async {
        let service = FakePairingService()
        service.refuse = true
        let tokens = MemoryTokens()
        let pairing = Pairing(service: service, tokens: tokens,
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))

        do {
            _ = try await pairing.pair("https://marcel.example.org/pair#used-code")
            XCTFail("should have been refused")
        } catch {}
        XCTAssertNil(tokens.value)
        XCTAssertNil(pairing.backend)
    }

    func testATokenTheKeychainRefusesLeavesThePhoneUnpaired() async {
        let tokens = MemoryTokens()
        tokens.failSave = true
        let pairing = Pairing(service: FakePairingService(), tokens: tokens,
                              backends: UserDefaultsPairedBackendStore(defaults: defaults))

        do {
            _ = try await pairing.pair("https://marcel.example.org/pair#the-code")
            XCTFail("should have failed")
        } catch {
            XCTAssertEqual(error as? KeychainError, KeychainError(status: -1))
        }
        XCTAssertNil(pairing.backend)
    }
}

/// The app token in memory.
/// A Keychain that cannot be read just now: locked, or busy (MAR-205).
struct UnreadableTokens: TokenStore {
    func token() throws -> String? { throw KeychainError(status: errSecInteractionNotAllowed) }
    func save(_ token: String) throws { throw KeychainError(status: errSecInteractionNotAllowed) }
    func delete() throws { throw KeychainError(status: errSecInteractionNotAllowed) }
}

final class MemoryTokens: TokenStore, @unchecked Sendable {
    private let lock = NSLock()
    private var stored: String?
    var failSave = false
    var failDelete = false

    var value: String? { lock.withLock { stored } }

    func token() throws -> String? { lock.withLock { stored } }
    func save(_ token: String) throws {
        if failSave { throw KeychainError(status: -1) }
        lock.withLock { stored = token }
    }
    func delete() throws {
        if failDelete { throw KeychainError(status: -1) }
        lock.withLock { stored = nil }
    }
}

/// The backend's `POST /pair`, answering as told and remembering what it was asked.
final class FakePairingService: PairingService, @unchecked Sendable {
    struct Refused: Error {}

    private let lock = NSLock()
    private var links: [PairingLink] = []
    private let answer: String
    private let assistant: Assistant?
    var refuse = false

    init(token: String = "app_token", assistant: Assistant? = nil) {
        answer = token
        self.assistant = assistant
    }

    var asked: [PairingLink] { lock.withLock { links } }

    func answer(for link: PairingLink) async throws -> PairingAnswer {
        lock.withLock { links.append(link) }
        if refuse { throw Refused() }
        return PairingAnswer(token: answer, assistant: assistant)
    }
}
