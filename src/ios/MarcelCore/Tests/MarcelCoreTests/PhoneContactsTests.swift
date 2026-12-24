import Foundation
import XCTest

@testable import MarcelCore

/// MAR-231: Marcel asks the phone's contacts for a person by name. Only the people that name matches leave the phone.
final class PhoneContactsTests: XCTestCase {
    private let anna = PhoneContact(
        name: "Anna Peeters", nickname: "Annie", organization: "Gent University",
        phones: [Labelled("mobile", "+32 470 12 34 56")], mails: [Labelled("work", "anna@ugent.example")],
        birthday: DateComponents(year: 1990, month: 4, day: 12),
        addresses: [Labelled("home", "Veldstraat 1, 9000 Gent, Belgium")])
    private let hanna = PhoneContact(name: "Hanna Pauwels", phones: [Labelled("mobile", "+32 470 99 99 99")])
    private let bob = PhoneContact(name: "Bob Janssens", phones: [Labelled("home", "09 123 45 67")])

    private func question(_ arguments: String) throws -> ContactsQuestion {
        try XCTUnwrap(ContactsQuestion(arguments: arguments))
    }

    // MARK: The question

    func testTheNameIsReadFromTheQuestion() throws {
        XCTAssertEqual(try question(#"{"name": "  Anna "}"#).name, "Anna")
    }

    func testAQuestionWithoutANameIsAWrongQuestion() {
        for arguments in ["", "{}", #"{"name": ""}"#, #"{"name": 7}"#, "not json"] {
            XCTAssertNil(ContactsQuestion(arguments: arguments), arguments)
        }
    }

    // MARK: Who matches

    func testAnnaGivesTheMatchingContactOnly() throws {
        let page = ContactsPage(try question(#"{"name": "Anna"}"#), contacts: [bob, hanna, anna])

        XCTAssertEqual(page.people, [anna])
    }

    func testEachWordStartsAWordOfTheNameWhateverItsCaseOrAccents() throws {
        let zoe = PhoneContact(name: "Zoë Peeters")
        let contacts = [anna, hanna, bob, zoe]

        XCTAssertEqual(ContactsPage(try question(#"{"name": "anna p"}"#), contacts: contacts).people, [anna])
        XCTAssertEqual(ContactsPage(try question(#"{"name": "PEE"}"#), contacts: contacts).people.map(\.name),
                       ["Anna Peeters", "Zoë Peeters"])
        XCTAssertEqual(ContactsPage(try question(#"{"name": "zoe"}"#), contacts: contacts).people, [zoe])
        XCTAssertEqual(ContactsPage(try question(#"{"name": "nna"}"#), contacts: contacts).people, [])
    }

    func testANicknameMatchesToo() throws {
        XCTAssertEqual(ContactsPage(try question(#"{"name": "Annie"}"#), contacts: [anna, bob]).people, [anna])
    }

    func testAnOrganizationOrANumberIsNoName() throws {
        XCTAssertEqual(ContactsPage(try question(#"{"name": "Gent"}"#), contacts: [anna]).people, [])
        XCTAssertEqual(ContactsPage(try question(#"{"name": "0470"}"#), contacts: [anna]).people, [])
    }

    func testAtMostTenPeopleAndHowManyMore() throws {
        let many = (1 ... 13).map { PhoneContact(name: "Anna \($0)") }

        let page = ContactsPage(try question(#"{"name": "Anna"}"#), contacts: many)

        XCTAssertEqual(page.people.map(\.name), (1 ... 10).map { "Anna \($0)" })
        XCTAssertEqual(page.more, 3)
        XCTAssertTrue(PhoneAnswer.contacts(page).json.contains(#""more":3"#))
    }

    // MARK: The answer, as marcel-agent's model reads it

    func testThePersonIsGivenWithNumbersMailsBirthdayAndAddresses() throws {
        let answer = PhoneAnswer.contacts(ContactsPage(try question(#"{"name": "Anna"}"#), contacts: [anna, bob]))

        XCTAssertEqual(answer.json, #"{"name":"Anna","people":[{"addresses":[{"address":"Veldstraat 1, 9000 Gent, "#
            + #"Belgium","label":"home"}],"birthday":"1990-04-12","mails":[{"address":"anna@ugent.example","#
            + #""label":"work"}],"name":"Anna Peeters","nickname":"Annie","organization":"Gent University","#
            + #""phones":[{"label":"mobile","number":"+32 470 12 34 56"}]}]}"#)
    }

    func testABirthdayWithoutAYearSaysOnlyTheDay() throws {
        var noYear = hanna
        noYear.birthday = DateComponents(month: 2, day: 9)

        let json = PhoneAnswer.contacts(ContactsPage(try question(#"{"name": "Hanna"}"#), contacts: [noYear])).json

        XCTAssertTrue(json.contains(#""birthday":"--02-09""#), json)
    }

    func testNobodyFoundIsAnEmptyList() throws {
        let answer = PhoneAnswer.contacts(ContactsPage(try question(#"{"name": "Xavier"}"#), contacts: [anna, bob]))

        XCTAssertEqual(answer.json, #"{"name":"Xavier","people":[]}"#)
    }

    func testWithoutPermissionTheAnswerSaysSoHonestly() {
        XCTAssertEqual(PhoneAnswer.notAllowed(to: "their contacts").json,
                       #"{"error":"The member has not allowed Marcel to see their contacts."}"#)
    }

    func testThePhoneAnswersItsContacts() {
        XCTAssertTrue(PhoneAnswer.tools.contains("phone_contacts"))
    }
}
