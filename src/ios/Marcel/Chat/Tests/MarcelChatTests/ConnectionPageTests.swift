import MarcelCore
import XCTest

@testable import MarcelChat

/// One connection's screen, per state: the words come from the answer, the rest from the spec.
@MainActor
final class ConnectionPageTests: XCTestCase {
    private var calendar: Calendar!

    override func setUp() async throws {
        calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Brussels")!
    }

    private func page(_ connection: Connection, assistant: String = "Marcel") -> ConnectionPage {
        ConnectionPage(connection, assistant: assistant, calendar: calendar)
    }

    private let lock = "Your sign-in goes straight to your family's Marcel at home and is kept locked there. "
        + "The AI never sees it."

    // MARK: Off

    func testOffWithAFormSaysWhatItDoesAndWhatYouFillIn() {
        let page = page(Sample.vault)

        XCTAssertEqual(page.title, "Vault")
        XCTAssertEqual(page.subtitle, "About vault")
        XCTAssertEqual(page.tools, [
            .init(summary: "I look at what is in your vault", how: "Without asking"),
            .init(summary: "I put an item in your vault", how: "Asks you first"),
        ])
        XCTAssertEqual(page.body, .off(signing: .init(title: "You fill in", detail: "Username and App password"),
                                       lock: lock, laterNote: nil))
        XCTAssertEqual(page.buttons, [.init(title: "Switch on and sign in", action: .openForm, isMain: true)])
    }

    func testThreeOrMoreFieldsAreJoinedWithCommasAndAnd() {
        let fields = [Sample.username, Sample.password, Connection.Field(name: "otp", label: "Code")]
        let page = page(Sample.make("vault", .off, fields: fields))

        guard case .off(let signing, _, _) = page.body else { return XCTFail("not off") }
        XCTAssertEqual(signing.detail, "Username, App password and Code")
    }

    func testNoToolsMeansNoCard() {
        XCTAssertEqual(page(Sample.make("vault", .off)).tools, [])
    }

    func testOffForTheOwnerWithFamilyFieldsSetsItUpForTheFamily() {
        let page = page(Sample.make("mail", .off, fields: [Sample.server, Sample.username]))
        XCTAssertEqual(page.buttons, [.init(title: "Set up for the family", action: .openForm, isMain: true)])
    }

    func testOffWithOAuthCannotBeSwitchedOnYet() {
        let page = page(Sample.make("google", .off, kind: .oauth))

        XCTAssertEqual(page.body, .off(
            signing: .init(title: "At Google itself", detail: "In a secure window. Marcel never sees your password"),
            lock: lock, laterNote: "Signing in at Google comes in a later version."))
        XCTAssertEqual(page.buttons,
                       [.init(title: "Switch on and continue to Google", action: .none, isMain: true, isEnabled: false)])
    }

    // MARK: On

    func testOnShowsWhatWasGivenNeverTheValues() {
        let page = page(Sample.make("vault", .on))

        XCTAssertEqual(page.body, .on(given: [.init(label: "Username", value: "Given"),
                                              .init(label: "App password", value: "Kept locked")], family: []))
        XCTAssertEqual(page.buttons, [.init(title: "Sign in again", action: .openForm, isMain: false),
                                      .init(title: "Switch off", action: .switchOff, isMain: false)])
    }

    func testOnForTheOwnerAlsoShowsTheFamilyFields() {
        let page = page(Sample.make("mail", .on, fields: [Sample.server, Sample.key, Sample.username]))

        XCTAssertEqual(page.body, .on(given: [.init(label: "Username", value: "Given")],
                                      family: [.init(label: "Server address", value: "Given"),
                                               .init(label: "Family key", value: "Kept locked")]))
    }

    func testOnWithOnlyFamilyFieldsOffersChange() {
        let page = page(Sample.make("mail", .on, fields: [Sample.server]))
        XCTAssertEqual(page.buttons.first?.title, "Change")
    }

    func testOnWithoutASignInIsAlwaysOnWithoutButtons() {
        let page = page(Sample.make("media", .on, kind: .none))
        XCTAssertEqual(page.body, .on(given: [], family: []))
        XCTAssertEqual(page.buttons, [])
    }

    // MARK: Stopped, waiting, not in this version

    func testStoppedSaysWhenAndWhyAndOffersToSignInAgain() {
        let stop = Connection.Stop(at: Date(timeIntervalSince1970: 1_797_062_400), reason: "the password was refused")
        let page = page(Sample.make("vault", .stopped, stopped: stop), assistant: "Juno")

        XCTAssertEqual(page.subtitle, "Stopped on 12 December")
        XCTAssertEqual(page.body, .stopped(
            bold: "Vault stopped working: the password was refused.",
            text: "That happens when a password was changed or withdrawn.",
            note: "Until you sign in again, Juno cannot use Vault. Nothing was lost."))
        XCTAssertEqual(page.buttons, [.init(title: "Sign in again", action: .openForm, isMain: true),
                                      .init(title: "Switch off", action: .switchOff, isMain: false)])
    }

    func testAReasonThatEndsInAFullStopGetsNoSecondOne() {
        let stop = Connection.Stop(at: nil, reason: "Refused.")
        guard case .stopped(let bold, _, _) = page(Sample.make("vault", .stopped, stopped: stop)).body else {
            return XCTFail("not stopped")
        }
        XCTAssertEqual(bold, "Vault stopped working: Refused.")
    }

    func testWaitingForTheOwnerHasNothingToFillIn() {
        let page = page(Sample.make("mail", .waitingForOwner))

        XCTAssertEqual(page.subtitle, "Not set up yet")
        XCTAssertEqual(page.body, .waiting(
            text: "Mail is not set up for your family yet. The owner does that once, for everyone. "
                + "After that you can switch it on here.",
            lock: "There is nothing for you to fill in."))
        XCTAssertEqual(page.buttons, [])
    }

    func testAStateOrKindThisVersionDoesNotKnowCannotBeSwitchedOn() {
        for connection in [Sample.make("paused", .unknown("paused")),
                           Sample.make("passkey", .off, kind: .unknown("passkey"))] {
            let page = page(connection)
            XCTAssertEqual(page.subtitle, "About \(connection.id)")
            XCTAssertEqual(page.body, .notInThisVersion("This version of the app cannot switch it on yet."))
            XCTAssertEqual(page.buttons, [])
        }
    }

    // MARK: Switch off

    func testSwitchingOffOffersToKeepItSwitchOffOrForget() {
        let sheet = SwitchOffSheet(Sample.make("vault", .on), assistant: "Marcel")

        XCTAssertEqual(sheet.title, "Switch off Vault?")
        XCTAssertEqual(sheet.text,
                       "Marcel stops using Vault, and your sign-in is removed from your family's Marcel.")
        XCTAssertEqual(sheet.choices, [
            .init(title: "Keep it on", forget: nil),
            .init(title: "Switch off", forget: false),
            .init(title: "Switch off and forget what Marcel learned", forget: true),
        ])
    }

    func testTheOwnerSwitchesAFamilyConnectionOffForEveryone() {
        let sheet = SwitchOffSheet(Sample.make("mail", .on, fields: [Sample.server, Sample.username]),
                                   assistant: "Marcel")

        XCTAssertEqual(sheet.text, "You set this up for the whole family. Switching it off switches it off for "
            + "everyone, and removes what you filled in from your family's Marcel.")
        XCTAssertEqual(sheet.choices, [.init(title: "Keep it on", forget: nil),
                                       .init(title: "Switch off for everyone", forget: false)])
    }

    func testSwitchingOffSendsTheChoiceAndTheScreenShowsTheNewAnswer() async {
        let client = HandConnections()
        client.listIs([Sample.make("vault", .on)])
        let model = ConnectionsModel(client: client, calendar: calendar)
        await model.load()
        client.changeAnswers(.success(Sample.make("vault", .off)))

        let done = await model.switchOff("vault", forget: true)

        XCTAssertTrue(done)
        XCTAssertEqual(client.asked.last, .switchOff("vault", forget: true))
        XCTAssertEqual(model.connection("vault")?.state, .off)
        XCTAssertEqual(model.page("vault")?.buttons.first?.title, "Switch on and sign in")

        _ = await model.switchOff("vault", forget: false)
        XCTAssertEqual(client.asked.last, .switchOff("vault", forget: false))
    }

    func testASwitchOffThatDoesNotGoThroughSaysWhy() async {
        let client = HandConnections()
        client.listIs([Sample.make("vault", .on)])
        let model = ConnectionsModel(client: client, calendar: calendar)
        await model.load()
        client.changeAnswers(.failure(.outOfReach))

        let done = await model.switchOff("vault", forget: false)

        XCTAssertFalse(done)
        XCTAssertEqual(model.switchOffProblem, "Your family's Marcel at home is out of reach. Try again in a moment.")
        XCTAssertEqual(model.connection("vault")?.state, .on)
    }
}
