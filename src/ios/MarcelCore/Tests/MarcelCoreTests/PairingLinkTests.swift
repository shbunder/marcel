import XCTest

@testable import MarcelCore

/// The pairing link the backend prints: `https://<backend address>/pair#<one-time code>`.
final class PairingLinkTests: XCTestCase {
    func testALinkGivesTheBackendsAddressAndTheCode() throws {
        let link = try PairingLink("https://marcel.example.org/pair#the-code")
        XCTAssertEqual(link.backend.absoluteString, "https://marcel.example.org")
        XCTAssertEqual(link.code, "the-code")
    }

    func testThePortAndAPathBeforePairBelongToTheAddress() throws {
        let link = try PairingLink("https://home.example.org:8443/marcel/pair#K7Q2M9")
        XCTAssertEqual(link.backend.absoluteString, "https://home.example.org:8443/marcel")
        XCTAssertEqual(link.code, "K7Q2M9")
    }

    func testSpaceAroundAPastedLinkIsIgnored() throws {
        let link = try PairingLink("  https://marcel.example.org/pair#the-code\n")
        XCTAssertEqual(link.code, "the-code")
    }

    func testABackendOnThisMachineMayUsePlainHTTP() throws {
        // What the backend prints when it runs on the laptop next to the simulator.
        for address in ["http://127.0.0.1:7420", "http://localhost:7420", "http://[::1]:7420"] {
            let link = try PairingLink("\(address)/pair#abc")
            XCTAssertEqual(link.backend.absoluteString, address)
            XCTAssertEqual(link.code, "abc")
        }
    }

    func testAnythingElseIsRefused() {
        let refused = [
            "",
            "hello",
            "the-code",
            "https://marcel.example.org",                    // no /pair, no code
            "https://marcel.example.org/pair",               // no code
            "https://marcel.example.org/pair#",              // an empty code
            "https://marcel.example.org/pair#two words",     // a code is one word
            "https://marcel.example.org/pair#" + String(repeating: "x", count: 201),  // longer than any code
            "https://marcel.example.org/pair?code=abc",      // the code is not in the fragment
            "https://marcel.example.org/pair?x=1#abc",       // nothing goes between /pair and the code
            "https://marcel.example.org/pairing#abc",
            "https://marcel.example.org/pair/more#abc",
            "https:///pair#abc",                             // no address
            "http://marcel.example.org/pair#abc",            // plain HTTP to another machine
            "https://someone:secret@marcel.example.org/pair#abc",
            "marcel://pair?code=abc",                        // the October app's link
            "ftp://marcel.example.org/pair#abc",
            "javascript:alert(1)//pair#abc",
        ]
        for text in refused {
            XCTAssertThrowsError(try PairingLink(text), "\"\(text)\" should be refused") { error in
                XCTAssertEqual(error as? PairingLinkError, .notAPairingLink)
            }
        }
    }

    func testTheRefusalSaysWhatALinkLooksLike() {
        let message = PairingLinkError.notAPairingLink.localizedDescription
        XCTAssertTrue(message.contains("/pair#"), message)
        XCTAssertFalse(message.contains("Error"), "plain words, not an error dump: \(message)")
    }
}
