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

    func testGroupsComeInTheSpecsOrderEachOnlyWhenItHasAConnectionRowsInTheAnswersOrder() async {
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

        XCTAssertEqual(model.groups.map(\.label), [
            "Needs you", "On", "Switch on", "Waiting for the owner", "Only for the owner", "Not for children",
        ])
        XCTAssertEqual(model.groups.map { $0.rows.map(\.id) }, [
            ["bank"], ["media", "notes"], ["vault", "photos"], ["mail"], ["admin"], ["kids"],
        ])
        XCTAssertEqual(model.groups.map(\.isNeedsYou), [true, false, false, false, false, false])
    }

    func testEachRowsSecondLineAndRightSide() async {
        let model = await loaded([
            Sample.make("bank", .stopped, stopped: twelfth),
            Sample.make("media", .on, kind: .none),
            Sample.make("notes", .on),
            Sample.make("vault", .off),
            Sample.make("mail", .waitingForOwner),
            Sample.make("admin", .ownerOnly),
            Sample.make("kids", .notForChildren),
        ])
        let rows = model.groups.flatMap(\.rows)

        XCTAssertEqual(rows.map(\.secondLine), [
            "Stopped on 12 December", "No sign-in needed", "About notes", "About vault",
            "The owner sets it up for the family first", "For the person who runs Marcel at home",
            "For the adults in the family",
        ])
        XCTAssertEqual(rows.map(\.trailing), [.signIn, .chevron, .chevron, .chevron, .chevron, .nothing, .nothing])
        XCTAssertEqual(rows.map(\.isAvailable), [true, true, true, true, true, false, false])
        XCTAssertEqual(rows.map(\.isDimmed), [false, false, false, false, false, true, true])
    }

    func testAStopWithoutATimeSaysStopped() async {
        let model = await loaded([Sample.make("bank", .stopped, stopped: .init(at: nil, reason: "gone"))])
        XCTAssertEqual(model.groups.first?.rows.first?.secondLine, "Stopped")
    }

    func testAnUnknownStateOrKindIsAGreyedRowWithItsDescriptionThatStillOpens() async {
        let model = await loaded([
            Sample.make("vault", .off),
            Sample.make("paused", .unknown("paused")),
            Sample.make("passkey", .off, kind: .unknown("passkey")),
            Sample.make("kids", .notForChildren, kind: .unknown("passkey")),
        ])

        XCTAssertEqual(model.groups.map(\.label), ["Switch on", "Not for children", nil])
        let last = model.groups.last!.rows
        XCTAssertEqual(last.map(\.id), ["paused", "passkey"])
        XCTAssertEqual(last.map(\.secondLine), ["About paused", "About passkey"])
        XCTAssertEqual(last.map(\.isDimmed), [true, true])
        XCTAssertEqual(last.map(\.isAvailable), [true, true])
        XCTAssertEqual(last.map(\.trailing), [.chevron, .chevron])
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
        XCTAssertEqual(model.groups.map(\.label), ["Switch on"])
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
