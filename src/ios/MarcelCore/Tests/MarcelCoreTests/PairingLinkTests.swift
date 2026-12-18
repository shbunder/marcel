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
        for address in ["http://127.0.0.1:7420", "http://localhost:7420", "http://[::1]:7420",
                        "http://LOCALHOST:7420"] {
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
            "http://marcel.example.org/pair",                // plain HTTP and no code: not a pairing link either
            "http://marcel.example.org/pair#two words",
            "http://marcel.example.org/pair?x=1#abc",
            "http://marcel.example.org/pairing#abc",
            "http://someone:secret@marcel.example.org/pair#abc",
            "http:///pair#abc",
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

    func testPlainHTTPToAnotherMachineIsRefusedForThatReason() {
        for text in ["http://192.168.1.20:7466/pair#abc", "http://marcel.example.org/pair#abc",
                     "HTTP://marcel.example.org/marcel/pair#abc", " http://[fd00::1]:7420/pair#abc\n",
                     // Another machine whose name only begins like this one.
                     "http://localhost.example.org/pair#abc", "http://127.0.0.1.example.org/pair#abc"] {
            XCTAssertThrowsError(try PairingLink(text), "\"\(text)\" should be refused") { error in
                XCTAssertEqual(error as? PairingLinkError, .notSafe, text)
            }
        }
    }

    func testTheRefusalOfPlainHTTPSaysWhatToAskFor() {
        XCTAssertEqual(
            PairingLinkError.notSafe.localizedDescription,
            "This link starts with http://, which is not safe. Ask the person who runs Marcel at home for a link "
                + "that starts with https://.")
    }

    func testTheRefusalSaysWhatALinkLooksLike() {
        XCTAssertEqual(
            PairingLinkError.notAPairingLink.localizedDescription,
            "That is not a Marcel pairing link. A link looks like https://…/pair#… and comes from the person who "
                + "runs Marcel at home.")
    }
}
