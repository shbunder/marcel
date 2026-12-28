import Foundation
import XCTest

@testable import MarcelCore

/// MAR-231: what the phone opens for each hand-off Marcel asks. Only ever a link iOS's own app opens with it filled
/// in: the member sends or starts it. Nothing here can send.
final class PhoneHandOffTests: XCTestCase {
    private func handOff(_ arguments: String) throws -> HandOff {
        try HandOff(arguments: arguments)
    }

    private func wrong(_ arguments: String) -> String? {
        do {
            _ = try HandOff(arguments: arguments)
            return nil
        } catch {
            return error.sentence
        }
    }

    // MARK: A message

    func testAMessageOpensMessagesWithTheNumberAndTheTextFilledIn() throws {
        let made = try handOff(#"{"kind": "message", "to": "+32 470 12 34 56", "text": "I'm late, 10 min & sorry"}"#)

        XCTAssertEqual(made.url.absoluteString, "sms:+32470123456&body=I%27m%20late%2C%2010%20min%20%26%20sorry")
        XCTAssertEqual(made.to, "+32470123456")
        XCTAssertEqual(made.app, "Messages")
    }

    func testAMessageWithoutTextOpensAnEmptyOne() throws {
        XCTAssertEqual(try handOff(#"{"kind": "message", "to": "09/123.45.67"}"#).url.absoluteString, "sms:091234567")
    }

    func testAMessageMayGoToAnAppleIDsMailAddress() throws {
        XCTAssertEqual(try handOff(#"{"kind": "message", "to": "anna@example.com", "text": "Hi"}"#).url.absoluteString,
                       "sms:anna%40example.com&body=Hi")
    }

    func testAPlusInTheTextIsNeverReadAsASpaceOrANewPart() throws {
        let made = try handOff(#"{"kind": "message", "to": "0470", "text": "+1 more&body=evil"}"#)

        XCTAssertEqual(made.url.absoluteString, "sms:0470&body=%2B1%20more%26body%3Devil")
    }

    // MARK: A mail

    func testAMailOpensMailWithAddressSubjectAndText() throws {
        let made = try handOff(#"{"kind": "mail", "to": "anna@example.com", "subject": "Saturday?", "text": "See you at 5"}"#)

        XCTAssertEqual(made.url.absoluteString, "mailto:anna%40example.com?subject=Saturday%3F&body=See%20you%20at%205")
        XCTAssertEqual(made.app, "Mail")
    }

    func testAMailWithoutSubjectOrTextOpensOnlyTheAddress() throws {
        XCTAssertEqual(try handOff(#"{"kind": "mail", "to": "anna@example.com"}"#).url.absoluteString,
                       "mailto:anna%40example.com")
    }

    func testAMailNeedsAMailAddress() {
        XCTAssertEqual(wrong(#"{"kind": "mail", "to": "Anna Peeters"}"#),
                       "to is the mail address for a mail, as anna@example.com.")
    }

    // MARK: A call

    func testACallOpensIOSsOwnQuestionWhetherToCall() throws {
        let made = try handOff(#"{"kind": "call", "to": "+32 (0)9 123 45 67", "text": "ignored"}"#)

        XCTAssertEqual(made.url.absoluteString, "tel:+32091234567")
        XCTAssertEqual(made.app, "Phone")
    }

    func testACallNeedsAPhoneNumber() {
        for to in ["Anna", "", "12", "0470; rm"] {
            XCTAssertEqual(wrong(#"{"kind": "call", "to": "\#(to)"}"#),
                           "to is a phone number for a call, as +32 470 12 34 56.", to)
        }
    }

    // MARK: A route

    func testARouteOpensMapsWithTheDestinationByCar() throws {
        let made = try handOff(#"{"kind": "route", "to": "Veldstraat 1, Gent"}"#)

        XCTAssertEqual(made.url.absoluteString, "https://maps.apple.com/?daddr=Veldstraat%201%2C%20Gent&dirflg=d")
        XCTAssertEqual(made.app, "Maps")
    }

    func testARouteOnFootOrByPublicTransport() throws {
        XCTAssertTrue(try handOff(#"{"kind": "route", "to": "Gent", "travel": "walking"}"#).url.absoluteString
            .hasSuffix("&dirflg=w"))
        XCTAssertTrue(try handOff(#"{"kind": "route", "to": "Gent", "travel": "transit"}"#).url.absoluteString
            .hasSuffix("&dirflg=r"))
    }

    func testARouteNeedsAPlace() {
        XCTAssertEqual(wrong(#"{"kind": "route", "to": "  "}"#), "to is the place or address the route goes to.")
    }

    // MARK: Wrong questions

    func testAnUnknownKindIsAWrongQuestion() {
        for arguments in [#"{"kind": "send", "to": "0470"}"#, #"{"to": "0470"}"#, "", "not json"] {
            XCTAssertEqual(wrong(arguments), "kind is message, mail, call or route.", arguments)
        }
    }

    // MARK: The answer, as marcel-agent's model reads it

    func testTheAnswerSaysItWasOpenedAndNeverThatItWasSent() throws {
        let answer = PhoneAnswer.handedOff(try handOff(#"{"kind": "message", "to": "+32 470 12 34 56", "text": "Hi"}"#))

        XCTAssertEqual(answer.json, #"{"app":"Messages","note":"Messages is open with it filled in. The member sends "#
            + #"it, or not; Marcel is not told.","opened":"message","sent":false,"to":"+32470123456"}"#)
    }

    func testForACallTheAnswerSaysTheMemberDecides() throws {
        let json = PhoneAnswer.handedOff(try handOff(#"{"kind": "call", "to": "0470"}"#)).json

        XCTAssertTrue(json.contains("iOS asks the member whether to call; the member decides"), json)
        XCTAssertTrue(json.contains(#""sent":false"#), json)
    }

    func testAPhoneThatCannotOpenItSaysSoAndThatNothingWasSent() throws {
        let answer = PhoneAnswer.couldNotOpen(try handOff(#"{"kind": "mail", "to": "anna@example.com"}"#))

        XCTAssertEqual(answer.json,
                       #"{"error":"This phone could not open Mail, so nothing was opened and nothing was sent.","sent":false}"#)
    }

    func testThePhoneAnswersHandOffs() {
        XCTAssertTrue(PhoneAnswer.tools.contains("phone_hand_off"))
    }
}
