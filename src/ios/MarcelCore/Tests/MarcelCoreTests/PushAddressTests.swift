import Foundation
import XCTest

@testable import MarcelCore

/// PUSH-1: the phone tells marcel-agent where Apple reaches it, so a reply that ends while the app is closed is
/// announced on the phone.
final class PushAddressTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var push: BackendPush!

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        push = BackendPush(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                           session: server.session)
    }

    func testTheAddressIsSentAsLowercaseHexWithWhichOfApplesAddressesReachesIt() async throws {
        server.on("PUT /push", .status(204))

        try await push.give(Data([0x0A, 0xFF, 0x10, 0x00]), sandbox: true)

        XCTAssertEqual(server.requests.count, 1)
        let sent = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(sent.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(sent.headers["Accept-Language"], "en", "a notification comes in the language of the phone")
        XCTAssertEqual(sent.headers["Content-Type"], "application/json")
        XCTAssertEqual(sent.json?["address"] as? String, "0aff1000")
        XCTAssertEqual(sent.json?["sandbox"] as? Bool, true)
    }

    func testAnAppFromTheAppStoreSaysSo() async throws {
        server.on("PUT /push", .status(204))

        try await push.give(Data([0x01]), sandbox: false)

        XCTAssertEqual(server.requests.first?.json?["sandbox"] as? Bool, false)
    }

    func testABackendThatRefusesIsAnError() async {
        server.on("PUT /push", .status(401))

        do {
            try await push.give(Data([0x01]), sandbox: true)
            XCTFail("a refusal must not pass as given")
        } catch {}
    }

    func testWithoutAPairedPhoneNothingIsSent() async {
        try? tokens.delete()

        do {
            try await push.give(Data([0x01]), sandbox: true)
            XCTFail("an unpaired phone has nowhere to send its address")
        } catch {}
        XCTAssertEqual(server.requests.count, 0)
    }
}
