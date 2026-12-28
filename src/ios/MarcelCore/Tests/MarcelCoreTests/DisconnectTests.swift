import Foundation
import XCTest

@testable import MarcelCore

/// MAR-261: "Disconnect this phone" also tells the home server, which then lets the phone's token in no longer and
/// sends nothing more to its push address. The phone disconnects whether or not the server can be told.
final class DisconnectTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var backends: MemoryBackends!
    private var pairing: Pairing!

    override func setUp() {
        (server, tokens, backends) = (StubServer(), MemoryTokens(), MemoryBackends())
        pairing = Pairing(service: FakePairingService(token: "the-app-token"), tokens: tokens, backends: backends)
    }

    private func leave() async throws -> Bool {
        _ = try await pairing.pair("https://marcel.example.org/pair#code")
        let tell = pairing.leave { BackendDisconnect(address: $0.address, session: self.server.session) }
        // Forgotten before the server is asked anything.
        XCTAssertNil(pairing.backend)
        XCTAssertEqual(server.requests.count, 0)
        return await tell()
    }

    func testTheServerIsToldWithTheTokenThePhoneHad() async throws {
        server.on("DELETE /phone", .status(204))

        let told = try await leave()

        XCTAssertTrue(told)
        let sent = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(server.requests.count, 1)
        XCTAssertEqual(sent.host, "marcel.example.org")
        XCTAssertEqual(sent.headers["Authorization"], "Bearer the-app-token")
        XCTAssertNil(try tokens.token())
    }

    func testAServerOutOfReachIsNotToldButThePhoneIsDisconnectedAnyway() async throws {
        server.on("DELETE /phone", .offline)

        let told = try await leave()

        XCTAssertFalse(told)
        XCTAssertNil(pairing.backend)
        XCTAssertNil(try tokens.token())
    }

    func testAServerThatNoLongerKnowsThePhoneCountsAsTold() async throws {
        server.on("DELETE /phone", .status(401))

        let told = try await leave()

        XCTAssertTrue(told)
    }

    func testAServerThatFailsIsNotTold() async throws {
        server.on("DELETE /phone", .status(500))

        let told = try await leave()

        XCTAssertFalse(told)
    }

    func testAPhoneThatWasNotPairedTellsNobody() async {
        let tell = pairing.leave { BackendDisconnect(address: $0.address, session: self.server.session) }

        let told = await tell()

        XCTAssertTrue(told)
        XCTAssertEqual(server.requests.count, 0)
    }

    func testAServerOutOfReachIsWaitedForAShortTimeOnly() {
        let configuration = BackendDisconnect.session().configuration

        XCTAssertEqual(configuration.timeoutIntervalForRequest, 10)
        XCTAssertEqual(configuration.timeoutIntervalForResource, 10)
    }
}
