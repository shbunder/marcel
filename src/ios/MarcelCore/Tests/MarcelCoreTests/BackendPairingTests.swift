import Foundation
import XCTest

@testable import MarcelCore

/// Real pairing: the link's code goes to `POST <backend>/pair`, and the token that comes back is the phone's.
final class BackendPairingTests: XCTestCase {
    private var server: StubServer!
    private var service: BackendPairingService!

    override func setUp() {
        server = StubServer()
        service = BackendPairingService(session: server.session)
    }

    private func link(_ text: String = "https://marcel.example.org/pair#the-one-time-code") throws -> PairingLink {
        try PairingLink(text)
    }

    func testTheCodeIsPostedAndTheTokenComesBack() async throws {
        server.on("POST /pair", .status(200, #"{"token": "new-app-token", "member": {"id": "ben", "name": "Ben"}}"#))

        let token = try await service.answer(for: try link()).token

        XCTAssertEqual(token, "new-app-token")
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.method, "POST")
        XCTAssertEqual(request.path, "/pair")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.json as? [String: String], ["code": "the-one-time-code"])
        XCTAssertNil(request.headers["Authorization"])
        XCTAssertEqual(request.headers["Accept-Language"], "en", "so the server's sentences come in the app's language")
    }

    func testTheLanguageSaidIsDutchOnlyWhenTheAppShowsDutch() {
        XCTAssertEqual(AppLanguage.code(for: ["nl"]), "nl")
        XCTAssertEqual(AppLanguage.code(for: ["nl-BE", "en"]), "nl")
        XCTAssertEqual(AppLanguage.code(for: ["en", "nl"]), "en")
        XCTAssertEqual(AppLanguage.code(for: []), "en")
        XCTAssertEqual(AppLanguage.current, "en", "the tests run in English")
    }

    func testALocalBackendIsAskedOnItsOwnPort() async throws {
        server.on("POST /pair", .status(200, #"{"token": "t"}"#))

        _ = try await service.answer(for: try link("http://127.0.0.1:7499/pair#code"))

        XCTAssertEqual(server.requests.first?.path, "/pair")
    }

    func testAUsedOrOldLinkSaysSoInOneSentence() async throws {
        server.on("POST /pair", .status(404, #"{"detail":"unknown, used or expired pairing code"}"#))

        do {
            _ = try await service.answer(for: try link())
            XCTFail("should have been refused")
        } catch {
            XCTAssertEqual(error as? PairingError, .linkNoLongerWorks)
            XCTAssertEqual(error.localizedDescription, "This link no longer works. Ask for a new one.")
        }
    }

    func testABackendOutOfReachOrAnsweringStrangelySaysSo() async throws {
        server.on("POST /pair", .offline)
        do {
            _ = try await service.answer(for: try link())
            XCTFail("should have failed")
        } catch {
            XCTAssertEqual(error as? PairingError, .unreachable)
        }

        server.on("POST /pair", .status(500, "oops"))
        do {
            _ = try await service.answer(for: try link())
            XCTFail("should have failed")
        } catch {
            XCTAssertEqual(error as? PairingError, .refused(500))
        }

        server.on("POST /pair", .status(200, #"{"no": "token"}"#))
        do {
            _ = try await service.answer(for: try link())
            XCTFail("should have failed")
        } catch {
            XCTAssertEqual(error as? PairingError, .refused(200))
        }
    }

    func testPairingThroughTheBackendKeepsItsTokenAndRemembersWhen() async throws {
        server.on("POST /pair", .status(200, #"{"token": "new-app-token"}"#))
        let tokens = MemoryTokens()
        let backends = MemoryBackends()
        let when = Date(timeIntervalSince1970: 1_797_152_400)
        let pairing = Pairing(service: service, tokens: tokens, backends: backends, clock: { when })

        let backend = try await pairing.pair("  https://marcel.example.org/pair#the-one-time-code\n")

        XCTAssertEqual(tokens.value, "new-app-token")
        XCTAssertEqual(backend, PairedBackend(address: URL(string: "https://marcel.example.org")!, pairedAt: when))
        XCTAssertEqual(pairing.backend, backend)
    }

    func testARefusedLinkLeavesThePhoneUnpaired() async throws {
        server.on("POST /pair", .status(404))
        let tokens = MemoryTokens()
        let pairing = Pairing(service: service, tokens: tokens, backends: MemoryBackends())

        _ = try? await pairing.pair("https://marcel.example.org/pair#used")

        XCTAssertNil(tokens.value)
        XCTAssertNil(pairing.backend)
    }

    func testForgettingThePhoneDropsTheTokenAndTheAddress() async throws {
        let tokens = MemoryTokens()
        let backends = MemoryBackends()
        let pairing = Pairing(service: FakePairingService(), tokens: tokens, backends: backends)
        _ = try await pairing.pair("https://marcel.example.org/pair#code")

        pairing.forget()

        XCTAssertNil(tokens.value)
        XCTAssertNil(backends.load())
        XCTAssertNil(pairing.backend)
    }

    func testAPairingKeptBeforeTheDateWasRecordedStillReads() throws {
        let old = Data(#"{"address": "https://marcel.example.org"}"#.utf8)
        let backend = try JSONDecoder().decode(PairedBackend.self, from: old)
        XCTAssertNil(backend.pairedAt)
        XCTAssertEqual(backend.address.absoluteString, "https://marcel.example.org")
    }
}

/// The backend's address in memory.
final class MemoryBackends: PairedBackendStore, @unchecked Sendable {
    private let lock = NSLock()
    private var kept: PairedBackend?
    var failSave = false

    func load() -> PairedBackend? { lock.withLock { kept } }
    func save(_ backend: PairedBackend) throws {
        if failSave { throw CocoaError(.coderInvalidValue) }
        lock.withLock { kept = backend }
    }
    func clear() { lock.withLock { kept = nil } }
}
