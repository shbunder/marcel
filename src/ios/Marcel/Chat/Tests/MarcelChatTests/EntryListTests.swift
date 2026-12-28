import MarcelCore
import XCTest

@testable import MarcelChat

/// A connection's list screen (KIT-12c, Kairos `design/connection-list-screen`): the member's entries with a name and
/// a link, and adding, renaming and removing one, against answers as the kit gives them.
@MainActor
final class EntryListPageTests: XCTestCase {
    func testTheListShowsEachCalendarsNameAndItsLinkShortened() {
        let page = EntryListPage(Sample.calendarList([Sample.work, Sample.club]))

        XCTAssertEqual(page.title, "Calendars")
        XCTAssertEqual(page.subtitle, "Calendars you subscribe to with a link")
        XCTAssertEqual(page.groupLabel, "My calendars")
        XCTAssertEqual(page.rows, [
            .init(id: "9444274c2376", name: "Work", detail: "calendar.example/work.ics"),
            .init(id: "0d3b9a2fb237", name: "Club", detail: "club.example/matches.ics"),
        ])
        XCTAssertEqual(page.addTitle, "Add a calendar")
    }

    func testAnEmptyListSaysHowToAddOne() {
        let page = EntryListPage(Sample.calendarList([]))

        XCTAssertEqual(page.rows, [])
        XCTAssertEqual(page.emptySentence, "No calendars yet. Add one with its link.")
    }

    func testASecretListShowsItsLinksAsKeptLocked() {
        let locked = Connection.EntryList.Entry(id: "1be13ce185cc", name: "Work", value: nil)
        let page = EntryListPage(Sample.calendarList([locked], secret: true))

        XCTAssertEqual(page.rows.map(\.detail), ["Kept locked"])
    }

    func testALinkIsShortenedToWhereItPoints() {
        XCTAssertEqual(EntryListPage.short("https://www.calendar.example/a/b.ics?key=1"), "calendar.example/a/b.ics")
        XCTAssertEqual(EntryListPage.short("webcal://club.example/"), "club.example")
        XCTAssertEqual(EntryListPage.short("not a link"), "not a link")
    }

    func testTheAddButtonNamesOneEntryOfTheList() {
        XCTAssertEqual(EntryListPage.one("Calendars"), "a calendar")
        XCTAssertEqual(EntryListPage.one("Addresses"), "an address")
        XCTAssertEqual(EntryListPage.one("Cities"), "a city")
        XCTAssertEqual(EntryListPage.one("Places"), "a place")
    }
}

@MainActor
final class EntryEditorTests: XCTestCase {
    private var client: HandConnections!
    private var model: ConnectionsModel!

    override func setUp() async throws {
        client = HandConnections()
        client.listIs([Sample.calendars()])
        model = ConnectionsModel(client: client, assistantName: "Juno")
        await model.load()
    }

    func testAddingSendsTheNameAndLinkTrimmedAndTheListShowsTheAnswer() async throws {
        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars"))
        XCTAssertEqual(editor.title, "Add a calendar")
        XCTAssertEqual(editor.buttonTitle, "Add")
        XCTAssertEqual(editor.valueLabel, "Link")
        XCTAssertEqual(editor.valueHelp, "The .ics or webcal address of the calendar")
        XCTAssertFalse(editor.canSend)

        editor.name = "  School "
        XCTAssertFalse(editor.canSend, "no link yet")
        editor.value = " https://school.example/holidays.ics\n"
        XCTAssertTrue(editor.canSend)
        let school = Connection.EntryList.Entry(id: "aa", name: "School", value: "https://school.example/holidays.ics")
        client.changeAnswers(.success(Sample.calendars([Sample.work, Sample.club, school])))

        await editor.send()

        XCTAssertEqual(client.asked.last, .change("ics_calendar", list: "calendars",
                                                 .add(name: "School", value: "https://school.example/holidays.ics")))
        XCTAssertEqual(editor.phase, .done)
        XCTAssertEqual(editor.value, "", "the link is not kept once sent")
        XCTAssertEqual(model.listPage("ics_calendar", list: "calendars")?.rows.map(\.name), ["Work", "Club", "School"])
    }

    func testALinkTheCheckRefusesShowsTheReasonAndKeepsWhatWasTyped() async throws {
        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars"))
        editor.name = "Old"
        editor.value = "https://calendar.example/withdrawn.ics"
        client.changeAnswers(.failure(.refused("The calendar could not be read: it answered 404")))

        await editor.send()

        XCTAssertEqual(editor.phase, .failed)
        XCTAssertEqual(editor.warning, "The calendar could not be read: it answered 404.")
        XCTAssertEqual(editor.value, "https://calendar.example/withdrawn.ics")
        XCTAssertEqual(model.listPage("ics_calendar", list: "calendars")?.rows.count, 2)
    }

    func testANameAlreadyTakenShowsTheServicesSentence() async throws {
        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars"))
        editor.name = "Work"
        editor.value = "https://x.example/a.ics"
        client.changeAnswers(.failure(.error("Calendars already has an entry named 'Work'")))

        await editor.send()

        XCTAssertEqual(editor.warning, "Calendars already has an entry named 'Work'.")
    }

    func testOutOfReachSaysSo() async throws {
        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars", entry: "9444274c2376"))
        client.changeAnswers(.failure(.outOfReach))

        await editor.remove()

        XCTAssertEqual(editor.warning, "Your family's Marcel at home is out of reach. Try again in a moment.")
    }

    func testAPhoneNoLongerKnownGoesBackToTheWelcome() async throws {
        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars"))
        editor.name = "Work 2"
        editor.value = "https://x.example/a.ics"
        client.changeAnswers(.failure(.signedOut))

        await editor.send()

        XCTAssertTrue(model.signedOut)
        XCTAssertEqual(editor.value, "")
    }

    func testAnEntryShowsItsNameAndWholeLinkAndOnlyANewNameCanBeSaved() async throws {
        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars", entry: "9444274c2376"))

        XCTAssertEqual(editor.title, "Work")
        XCTAssertEqual(editor.name, "Work")
        XCTAssertEqual(editor.valueShown, "https://calendar.example/work.ics")
        XCTAssertEqual(editor.valueNote, "To change the link, remove it and add it again.")
        XCTAssertEqual(editor.buttonTitle, "Save the name")
        XCTAssertFalse(editor.canSend, "the name did not change")
        editor.name = " "
        XCTAssertFalse(editor.canSend, "a name is needed")
        editor.name = "Office"
        XCTAssertTrue(editor.canSend)
        client.changeAnswers(.success(Sample.calendars([
            .init(id: Sample.work.id, name: "Office", value: Sample.work.value), Sample.club,
        ])))

        await editor.send()

        XCTAssertEqual(client.asked.last, .change("ics_calendar", list: "calendars",
                                                 .rename(entry: "9444274c2376", name: "Office")))
        XCTAssertEqual(editor.phase, .done)
        XCTAssertEqual(model.listPage("ics_calendar", list: "calendars")?.rows.map(\.name), ["Office", "Club"])
    }

    func testRemovingAsksInOneLineThenSendsTheRemoval() async throws {
        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars", entry: "9444274c2376"))
        XCTAssertEqual(editor.removeTitle, "Remove this calendar")
        XCTAssertEqual(editor.removeQuestion, "Remove Work? Juno stops reading it.")
        client.changeAnswers(.success(Sample.calendars([Sample.club])))

        await editor.remove()

        XCTAssertEqual(client.asked.last, .change("ics_calendar", list: "calendars", .remove(entry: "9444274c2376")))
        XCTAssertEqual(editor.phase, .done)
        XCTAssertFalse(editor.isRemoving)
        XCTAssertEqual(model.listPage("ics_calendar", list: "calendars")?.rows.map(\.name), ["Club"])
    }

    func testALockedLinkIsShownAsKeptLocked() async throws {
        client.listIs([Sample.calendars([.init(id: "1be13ce185cc", name: "Work", value: nil)], secret: true)])
        await model.load()

        let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars", entry: "1be13ce185cc"))

        XCTAssertEqual(editor.valueShown, "Kept locked")
    }

    func testAnEntryOrListThatIsGoneOpensNothing() {
        XCTAssertNil(model.editor("ics_calendar", list: "calendars", entry: "gone"))
        XCTAssertNil(model.editor("ics_calendar", list: "places"))
        XCTAssertNil(model.listPage("vault", list: "calendars"))
    }
}

/// How the connection's own screen and the list of connections lead to the list.
@MainActor
final class ConnectionWithListsTests: XCTestCase {
    private func page(_ connection: Connection) -> ConnectionPage {
        ConnectionPage(connection, assistant: "Marcel", calendar: Calendar(identifier: .gregorian))
    }

    func testAConnectionWithOnlyAListShowsTheListAndNoSignIn() {
        let page = page(Sample.calendars())

        XCTAssertEqual(page.body, .lists(lock: ConnectionPage.listLock))
        XCTAssertEqual(page.lists, [.init(id: "calendars", title: "Calendars", detail: "Work and Club")])
        XCTAssertEqual(page.buttons, [])
    }

    func testOffWithAnEmptyListLeadsToTheListNotToAForm() {
        let page = page(Sample.calendars([]))

        XCTAssertEqual(page.body, .lists(lock: ConnectionPage.listLock))
        XCTAssertEqual(page.lists.map(\.detail), ["None yet"])
        XCTAssertEqual(page.buttons, [])
    }

    func testAConnectionNotOpenToTheMemberShowsNoList() {
        var closed = Sample.calendars()
        closed.state = .notForChildren
        XCTAssertEqual(page(closed).lists, [])
    }

    func testAFormConnectionWithAListKeepsItsSignInAndShowsTheList() {
        var vault = Sample.make("vault", .on)
        vault.lists = [Sample.calendarList([Sample.work])]

        let page = page(vault)

        guard case .on = page.body else { return XCTFail("not on") }
        XCTAssertEqual(page.lists.map(\.detail), ["Work"])
    }

    func testTheRowInTheListOfConnectionsNamesTheCalendars() async {
        let client = HandConnections()
        client.listIs([Sample.calendars()])
        let model = ConnectionsModel(client: client)
        await model.load()

        XCTAssertEqual(model.groups.first?.rows.first?.secondLine, "Work and Club")
    }
}
