import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The look of the connection screens, light and dark, compared with the PNGs in `__Snapshots__`.
@MainActor
final class ConnectionSnapshotTests: XCTestCase {
    private func model(_ connections: [Connection]) async -> ConnectionsModel {
        let client = HandConnections()
        client.listIs(connections)
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Brussels")!
        let model = ConnectionsModel(client: client, calendar: calendar)
        await model.load()
        return model
    }

    private func screen(_ content: some View) -> some View {
        Screen(content: content)
    }

    private struct Screen<Content: View>: View {
        var content: Content
        @Environment(\.colorScheme) private var scheme

        var body: some View {
            content
                .padding(ConnectionMetrics.inset)
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .background(Neutral.background(scheme).color)
        }
    }

    func testTheList() async {
        let stop = Connection.Stop(at: Date(timeIntervalSince1970: 1_797_062_400), reason: "the password was refused")
        let model = await model([
            Sample.make("bank", .stopped, icon: "building.columns", stopped: stop),
            Sample.make("media", .on, kind: .none, icon: "film"),
            Sample.vault,
            Sample.make("mail", .waitingForOwner, icon: "envelope"),
            Sample.make("admin", .ownerOnly, icon: "gearshape"),
            Sample.make("paused", .unknown("paused"), icon: "no.such.symbol"),
        ])

        Snapshot.assert(screen(ConnectionsListContent(model: model, back: {}, open: { _ in })), named: "ConnectionsList",
                        padding: 0)
    }

    /// One connection's page with its buttons, off and on.
    func testOneConnectionsPage() async throws {
        for (name, connection) in [("ConnectionOff", Sample.vault),
                                   ("ConnectionOn", Sample.make("vault", .on, fields: [Sample.username, Sample.password],
                                                                reads: Sample.vault.reads))] {
            let model = await model([connection])
            let page = try XCTUnwrap(model.page("vault"))
            Snapshot.assert(screen(VStack(spacing: 24) {
                ConnectionDetailContent(page: page)
                ConnectionButtons(page: page) { _ in }
            }), named: name, variants: [.light, .largestOrdinaryText, .firstLargeText, .largestText], padding: 0)
        }
    }

    func testTheForm() async throws {
        let model = await model([Sample.vault])
        let form = try XCTUnwrap(model.form("vault"))

        Snapshot.assert(screen(VStack(spacing: 24) {
            SignInFormContent(form: form)
            SignInFormButton(form: form)
        }.environment(\.fieldsDrawnStill, true)), named: "SignInForm", variants: [.light, .dark], padding: 0)
    }

    /// A connection's list (KIT-12c, Kairos `design/connection-list-screen`): the calendars with their links, and empty.
    func testTheListOfCalendars() async throws {
        let model = await model([Sample.calendars()])
        let page = try XCTUnwrap(model.listPage("ics_calendar", list: "calendars"))
        Snapshot.assert(screen(VStack(spacing: 24) {
            EntryListContent(page: page, back: {}, open: { _ in })
            WideButton(title: page.addTitle, isMain: true) {}
        }), named: "EntryList", padding: 0)

        let emptyModel = await self.model([Sample.calendars([])])
        let empty = try XCTUnwrap(emptyModel.listPage("ics_calendar", list: "calendars"))
        Snapshot.assert(screen(VStack(spacing: 24) {
            EntryListContent(page: empty, back: {}, open: { _ in })
            WideButton(title: empty.addTitle, isMain: true) {}
        }), named: "EntryListEmpty", variants: [.light], padding: 0)
    }

    /// The calendar connection's own screen, which leads to the list.
    func testAConnectionWithAList() async throws {
        let model = await model([Sample.calendars()])
        let page = try XCTUnwrap(model.page("ics_calendar"))
        Snapshot.assert(screen(ConnectionDetailContent(page: page)), named: "ConnectionWithList",
                        variants: [.light, .dark], padding: 0)
    }

    /// Adding a calendar, refused; and one calendar, to rename or remove.
    func testAddingRenamingAndRemoving() async throws {
        let client = HandConnections()
        client.listIs([Sample.calendars()])
        let model = ConnectionsModel(client: client)
        await model.load()
        let adding = try XCTUnwrap(model.editor("ics_calendar", list: "calendars"))
        adding.name = "Old"
        adding.value = "https://calendar.example/withdrawn.ics"
        client.changeAnswers(.failure(.refused("The calendar could not be read: it answered 404")))
        await adding.send()
        let one = try XCTUnwrap(model.editor("ics_calendar", list: "calendars", entry: Sample.work.id))

        for (name, editor) in [("EntryAdd", adding), ("EntryOne", one)] {
            Snapshot.assert(screen(VStack(spacing: 24) {
                EntryEditorContent(editor: editor)
                EntryEditorButtons(editor: editor) {}
            }.environment(\.fieldsDrawnStill, true)), named: name, variants: [.light, .dark, .largestText], padding: 0)
        }
    }

    func testTheWarningColoursAreReadable() {
        for scheme in [ColorScheme.light, .dark] {
            let contrast = ConnectionColors.warningText(scheme).contrast(with: ConnectionColors.warningBackground(scheme))
            XCTAssertGreaterThanOrEqual(contrast, 4.5, "\(scheme)")
        }
    }
}
