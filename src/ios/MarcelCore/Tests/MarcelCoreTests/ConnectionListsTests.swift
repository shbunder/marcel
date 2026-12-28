import Foundation
import XCTest

@testable import MarcelCore

/// A connection's lists (KIT-12c): the member's own entries, such as the calendars they subscribe to by link. The
/// answers in Fixtures/calendars*.json were recorded from the kit's real service (src/kit), with the calendar list not
/// secret, as the owner chose (2026-12-23), and once secret, as the kit's README example has it.
final class ConnectionListsDecodingTests: XCTestCase {
    private func fixture(_ name: String) throws -> Data {
        try Data(contentsOf: ReplyTests.fixtures.appending(path: name))
    }

    func testTheKitsCalendarListIsReadWithEachEntrysNameAndLink() throws {
        let calendars = try XCTUnwrap(Connection.list(from: fixture("calendars.json")).first)

        XCTAssertEqual(calendars.id, "ics_calendar")
        XCTAssertEqual(calendars.state, .on)
        XCTAssertEqual(calendars.signIn.kind, .none)
        XCTAssertTrue(calendars.isUnderstood)
        XCTAssertEqual(calendars.lists, [
            Connection.EntryList(
                id: "calendars", label: "Calendars", help: "Calendars you subscribe to with a link",
                value: .init(label: "Link", help: "The .ics or webcal address of the calendar", example: nil,
                             link: nil, secret: false),
                entries: [.init(id: "9444274c2376", name: "Work", value: "https://calendar.example/work.ics"),
                          .init(id: "0d3b9a2fb237", name: "Club", value: "webcal://club.example/matches.ics")]),
        ])
    }

    func testASecretListHasEntriesWithoutValues() throws {
        let calendars = try XCTUnwrap(Connection.list(from: fixture("calendars-secret.json")).first)

        let list = try XCTUnwrap(calendars.lists.first)
        XCTAssertTrue(list.value.secret)
        XCTAssertEqual(list.entries.map(\.name), ["Work"])
        XCTAssertEqual(list.entries.map(\.value), [nil])
    }

    func testAConnectionWithoutListsHasNone() throws {
        let read = try Connection.list(from: fixture("connections.json"))
        XCTAssertEqual(read.map(\.lists), [[], []])
    }

    func testAListOrEntryThatCannotBeReadIsLeftOutAndTheRestStays() throws {
        let read = try Connection.list(from: Data(#"""
            {"connections": [{"id": "c", "name": "C", "state": "on", "signIn": {"kind": "none"}, "lists": [
              {"label": "No id"},
              7,
              {"id": "places", "entries": [{"name": "no id"}, {"id": "a1", "name": "Home", "value": 12},
                                           {"id": "b2"}, "x"],
               "value": {"secret": "maybe"}}
            ]}]}
            """#.utf8))

        let list = try XCTUnwrap(read.first?.lists.first)
        XCTAssertEqual(read.first?.lists.count, 1)
        XCTAssertEqual(list.label, "places")
        XCTAssertEqual(list.help, "")
        XCTAssertEqual(list.value.label, "Value")
        // A secret flag the app cannot read is taken as secret, as for a field.
        XCTAssertTrue(list.value.secret)
        XCTAssertEqual(list.entries, [.init(id: "a1", name: "Home", value: nil), .init(id: "b2", name: "b2", value: nil)])
    }

    func testAListsHelpLinkIsKeptOnlyWhenItIsHttps() throws {
        let read = try Connection.list(from: Data(#"""
            {"connections": [{"id": "c", "state": "on", "signIn": {"kind": "none"}, "lists": [
              {"id": "a", "value": {"label": "Town", "link": "https://weather.example/towns", "example": "Leuven"}},
              {"id": "b", "value": {"label": "Town", "link": "http://weather.example/towns"}}
            ]}]}
            """#.utf8))

        let lists = try XCTUnwrap(read.first?.lists)
        XCTAssertEqual(lists[0].value.link, URL(string: "https://weather.example/towns"))
        XCTAssertEqual(lists[0].value.example, "Leuven")
        XCTAssertNil(lists[1].value.link)
    }
}

/// The three list requests, against a pretend marcel-agent: the routes of KIT-12b, the body, the token, and the
/// answer as the kit gives it.
final class BackendConnectionListsTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var client: BackendConnections!

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        client = BackendConnections(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                                    session: server.session)
    }

    private func answer(_ name: String) throws -> String {
        try String(contentsOf: ReplyTests.fixtures.appending(path: name), encoding: .utf8)
    }

    private func failure(_ work: () async throws -> Any) async -> ConnectionsError? {
        do {
            _ = try await work()
            return nil
        } catch {
            return error as? ConnectionsError
        }
    }

    func testAddingSendsTheNameAndLinkAndGivesTheConnectionAsItNowIs() async throws {
        server.on("POST /connections/ics_calendar/lists/calendars/entries", .status(200, try answer("calendars-added.json")))

        let now = try await client.change("ics_calendar", list: "calendars",
                                          .add(name: "Work", value: "https://calendar.example/work.ics"))

        XCTAssertEqual(now.lists.first?.entries.map(\.name), ["Work"])
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.method, "POST")
        XCTAssertEqual(request.path, "/connections/ics_calendar/lists/calendars/entries")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.json as NSDictionary?,
                       ["name": "Work", "value": "https://calendar.example/work.ics"] as NSDictionary)
    }

    func testRenamingSendsOnlyTheNewName() async throws {
        let path = "/connections/ics_calendar/lists/calendars/entries/9444274c2376/rename"
        server.on("POST \(path)", .status(200, try answer("calendars-renamed.json")))

        let now = try await client.change("ics_calendar", list: "calendars", .rename(entry: "9444274c2376", name: "Office"))

        XCTAssertEqual(now.lists.first?.entries.map(\.name), ["Office", "Club"])
        XCTAssertEqual(server.requests.first?.path, path)
        XCTAssertEqual(server.requests.first?.json as NSDictionary?, ["name": "Office"] as NSDictionary)
    }

    func testRemovingSendsAnEmptyBody() async throws {
        let path = "/connections/ics_calendar/lists/calendars/entries/9444274c2376/remove"
        server.on("POST \(path)", .status(200, try answer("calendars-removed.json")))

        let now = try await client.change("ics_calendar", list: "calendars", .remove(entry: "9444274c2376"))

        XCTAssertEqual(now.lists.first?.entries.map(\.name), ["Club"])
        XCTAssertEqual(server.requests.first?.path, path)
        XCTAssertEqual(server.requests.first?.json as NSDictionary?, [:] as NSDictionary)
    }

    func testAnEntryTheCheckRefusesGivesTheChecksReason() async {
        // As the kit answered, recorded.
        server.on("POST /connections/ics_calendar/lists/calendars/entries",
                  .status(422, #"{"refused": "The calendar could not be read: it answered 404"}"#))

        let error = await failure {
            try await self.client.change("ics_calendar", list: "calendars", .add(name: "Old", value: "https://x/y.ics"))
        }

        XCTAssertEqual(error, .refused("The calendar could not be read: it answered 404"))
    }

    func testANameAlreadyTakenGivesTheServicesSentence() async {
        server.on("POST /connections/ics_calendar/lists/calendars/entries",
                  .status(400, #"{"error": "Calendars already has an entry named 'Work'"}"#))

        let error = await failure {
            try await self.client.change("ics_calendar", list: "calendars", .add(name: "Work", value: "https://x/y.ics"))
        }

        XCTAssertEqual(error, .error("Calendars already has an entry named 'Work'"))
    }

    func testEachNameInTheAddressStaysOnePart() async throws {
        server.on("POST /connections/a/b/lists/c/d/entries/e/f/remove", .status(200, "{}"))

        _ = try? await client.change("a/b", list: "c/d", .remove(entry: "e/f"))

        XCTAssertEqual(server.requests.first?.rawPath, "/connections/a%2Fb/lists/c%2Fd/entries/e%2Ff/remove")
    }
}
