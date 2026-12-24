import MarcelCore
import XCTest

@testable import MarcelChat

/// The Connections list: drawn from the answer alone, grouped as the spec says (experience.md, "Building the
/// connection screens"), with loading, empty and out of reach.
@MainActor
final class ConnectionsListTests: XCTestCase {
    private var client: HandConnections!
    private var model: ConnectionsModel!
    private var calendar: Calendar!

    override func setUp() async throws {
        client = HandConnections()
        calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Brussels")!
        model = ConnectionsModel(client: client, calendar: calendar)
    }

    private func loaded(_ connections: [Connection]) async -> ConnectionsModel {
        client.listIs(connections)
        await model.load()
        return model
    }

    /// 12 December 2026, 08:00 UTC.
    private let twelfth = Connection.Stop(at: Date(timeIntervalSince1970: 1_797_062_400), reason: "the password was refused")

    func testTheTitleAndLine() {
        XCTAssertEqual(model.title, "Connections")
        XCTAssertEqual(model.subtitle, "Only your Marcel uses your sign-ins.")
        model.assistantName = "Juno"
        XCTAssertEqual(model.subtitle, "Only Juno uses your sign-ins.")
    }

    /// MAR-210: at most three groups, Needs you, On and Available, each only when it has a connection, rows in the
    /// answer's order. What is not for this member (only for the owner, not for children) is not shown at all.
    func testThreeGroupsAtMostAndWhatIsNotForThisMemberIsNotShown() async {
        let model = await loaded([
            Sample.make("kids", .notForChildren),
            Sample.make("admin", .ownerOnly),
            Sample.make("mail", .waitingForOwner),
            Sample.make("vault", .off),
            Sample.make("media", .on, kind: .none),
            Sample.make("notes", .on),
            Sample.make("bank", .stopped, stopped: twelfth),
            Sample.make("photos", .off),
        ])

        XCTAssertEqual(model.groups.map(\.label), ["Needs you", "On", "Available"])
        XCTAssertEqual(model.groups.map { $0.rows.map(\.id) }, [
            ["bank"], ["media", "notes"], ["mail", "vault", "photos"],
        ])
        XCTAssertEqual(model.groups.map(\.isNeedsYou), [true, false, false])
    }

    func testAListOfOnlyWhatIsNotForThisMemberShowsNoGroup() async {
        let model = await loaded([Sample.make("admin", .ownerOnly), Sample.make("kids", .notForChildren)])
        XCTAssertEqual(model.groups, [])
    }

    func testEachRowsSecondLineAndRightSide() async {
        let model = await loaded([
            Sample.make("bank", .stopped, stopped: twelfth),
            Sample.make("media", .on, kind: .none),
            Sample.make("notes", .on),
            Sample.make("vault", .off),
            Sample.make("mail", .waitingForOwner),
        ])
        let rows = model.groups.flatMap(\.rows)

        XCTAssertEqual(rows.map(\.secondLine), [
            "Stopped on 12 December", "No sign-in needed", "About notes", "About vault",
            "The owner sets it up for the family first",
        ])
        XCTAssertEqual(rows.map(\.trailing), [.signIn, .chevron, .chevron, .chevron, .chevron])
        XCTAssertEqual(rows.map(\.isDimmed), [false, false, false, false, false])
    }

    func testAStopWithoutATimeSaysStopped() async {
        let model = await loaded([Sample.make("bank", .stopped, stopped: .init(at: nil, reason: "gone"))])
        XCTAssertEqual(model.groups.first?.rows.first?.secondLine, "Stopped")
    }

    /// A connection this version does not understand comes last under Available, greyed, and still opens: its page
    /// says to update the app. One that is not for this member stays hidden, understood or not.
    func testAnUnknownStateOrKindIsAGreyedRowAtTheEndOfAvailableThatStillOpens() async {
        let model = await loaded([
            Sample.make("paused", .unknown("paused")),
            Sample.make("vault", .off),
            Sample.make("passkey", .off, kind: .unknown("passkey")),
            Sample.make("kids", .notForChildren, kind: .unknown("passkey")),
        ])

        XCTAssertEqual(model.groups.map(\.label), ["Available"])
        let rows = model.groups.last!.rows
        XCTAssertEqual(rows.map(\.id), ["vault", "paused", "passkey"])
        XCTAssertEqual(rows.map(\.secondLine), ["About vault", "About paused", "About passkey"])
        XCTAssertEqual(rows.map(\.isDimmed), [false, true, true])
        XCTAssertEqual(rows.map(\.trailing), [.chevron, .chevron, .chevron])
    }

    func testTheIconIsTheNamedSymbolOrAPlugWhenMissingOrUnknown() {
        let phone: (String) -> Bool = { ["lock", "powerplug"].contains($0) }

        XCTAssertEqual(ConnectionRow.symbol(for: "lock", exists: phone), "lock")
        XCTAssertEqual(ConnectionRow.symbol(for: nil, exists: phone), "powerplug")
        XCTAssertEqual(ConnectionRow.symbol(for: "not.a.symbol", exists: phone), "powerplug")
        XCTAssertEqual(ConnectionRow.symbol(for: "", exists: phone), "powerplug")
    }

    func testTheSheetsLineCountsTheStoppedConnections() async {
        XCTAssertEqual(model.sheetLine, "Your sign-ins")
        _ = await loaded([Sample.make("vault", .off), Sample.make("bank", .stopped, stopped: twelfth)])
        XCTAssertEqual(model.sheetLine, "1 needs signing in again")
        _ = await loaded([Sample.make("a", .stopped), Sample.make("b", .stopped), Sample.make("c", .on)])
        XCTAssertEqual(model.sheetLine, "2 need signing in again")
        XCTAssertEqual(model.needsYou, 2)
    }

    // MARK: Loading

    func testItShowsLoadingUntilTheAnswerArrives() async {
        XCTAssertEqual(model.phase, .loading)
        _ = await loaded([Sample.vault])
        XCTAssertEqual(model.phase, .loaded)
        XCTAssertEqual(client.asked, [.list])
    }

    func testNoConnectionsSaysWhoAddsThem() async {
        let model = await loaded([])
        XCTAssertEqual(model.phase, .loaded)
        XCTAssertEqual(model.groups, [])
        XCTAssertEqual(model.emptySentence,
                       "No connections yet. The person who runs Marcel at home adds them.")
    }

    func testOutOfReachShowsTheSentenceAndTryAgainLoadsAgain() async {
        client.listFails(.outOfReach)
        await model.load()

        XCTAssertEqual(model.phase, .failed("Your family's Marcel at home is out of reach. Try again in a moment."))
        XCTAssertEqual(model.groups, [])

        client.listIs([Sample.vault])
        await model.load()
        XCTAssertEqual(model.phase, .loaded)
        XCTAssertEqual(model.groups.map(\.label), ["Available"])
    }

    func testAnotherRefusalShowsItsOwnSentence() async {
        client.listFails(.error("The connection service gave an answer Marcel could not use."))
        await model.load()
        XCTAssertEqual(model.phase, .failed("The connection service gave an answer Marcel could not use."))
    }

    func testAPhoneTheBackendNoLongerKnowsSignsOut() async {
        client.listFails(.signedOut)
        await model.load()
        XCTAssertTrue(model.signedOut)
    }

    func testLoadingAgainKeepsTheListUntilTheNewAnswerReplacesIt() async {
        _ = await loaded([Sample.vault])
        client.listIs([Sample.make("vault", .on)])

        await model.load()

        XCTAssertEqual(model.connections.map(\.state), [.on])
        XCTAssertEqual(client.asked, [.list, .list])
    }
}
