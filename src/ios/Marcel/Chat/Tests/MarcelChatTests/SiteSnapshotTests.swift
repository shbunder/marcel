import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The look of "Sites Marcel signs in to" and of adding a site (MAR-359), compared with the PNGs in `__Snapshots__`.
@MainActor
final class SiteSnapshotTests: XCTestCase {
    private var sites: HandSites!
    private var model: ConnectionsModel!

    override func setUp() async throws {
        let client = HandConnections()
        client.listIs([SampleSite.browser])
        sites = HandSites()
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Brussels")!
        model = ConnectionsModel(client: client, sites: sites, calendar: calendar)
        await model.load()
    }

    private struct Screen<Content: View>: View {
        var content: Content
        @Environment(\.colorScheme) private var scheme

        var body: some View {
            content
                .padding(ConnectionMetrics.inset)
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .background(Neutral.background(scheme).color)
                .environment(\.fieldsDrawnStill, true)
        }
    }

    private func steps(_ setUp: SiteSetUp) -> some View {
        Screen(content: VStack(spacing: 24) {
            SiteSetUpContent(setUp: setUp)
            SiteSetUpButtons(setUp: setUp) {}
        })
    }

    private func started(_ look: SiteLook = HandSites.look) async throws -> SiteSetUp {
        sites.lookAnswers(.success(look))
        let setUp = try XCTUnwrap(model.sites).setUp()
        setUp.address = "shop.test"
        await setUp.look()
        return setUp
    }

    /// The section on the browser's page: sites in every state that shows.
    func testTheSitesSection() async throws {
        sites.listIs(SampleSite.all)
        let shown = try XCTUnwrap(model.sites)
        await shown.load()

        Snapshot.assert(Screen(content: SitesSection(model: shown, add: {}, loads: false)), named: "Sites", padding: 0)
    }

    func testTheSitesSectionEmpty() async throws {
        let shown = try XCTUnwrap(model.sites)
        await shown.load()

        Snapshot.assert(Screen(content: SitesSection(model: shown, add: {}, loads: false)), named: "SitesEmpty",
                        variants: [.light], padding: 0)
    }

    func testTheAddress() async throws {
        let setUp = try XCTUnwrap(model.sites).setUp()
        Snapshot.assert(steps(setUp), named: "SiteAddress", variants: [.light, .dark], padding: 0)
    }

    /// The name the password will be used at, with the picture and the words about what signing in gives.
    func testTheNameQuestion() async throws {
        let setUp = try await started()
        Snapshot.assert(steps(setUp), named: "SiteName", padding: 0)
    }

    func testAForeignName() async throws {
        let setUp = try await started(SiteLook(setUp: "s1", name: SiteName(name: "xn--shp-5qa.test", shownName: "shöp.test",
                                                                           foreign: true), picture: SamplePicture.page))
        Snapshot.assert(steps(setUp), named: "SiteNameForeign", variants: [.light], padding: 0)
    }

    func testTheUserNameAndPassword() async throws {
        let setUp = try await started()
        await setUp.yesToName()
        setUp.userName = "anna@example.com"
        setUp.password = "made-up-pw"
        Snapshot.assert(steps(setUp), named: "SiteSignIn", padding: 0)
    }

    func testACode() async throws {
        let setUp = try await started()
        sites.stepsAnswer(.success(.code))
        await setUp.yesToName()
        setUp.userName = "anna"
        setUp.password = "made-up-pw"
        await setUp.signIn()
        Snapshot.assert(steps(setUp), named: "SiteCode", variants: [.light], padding: 0)
    }

    /// "Are you signed in here?" under the picture of the page after signing in.
    func testAreYouSignedInHere() async throws {
        let setUp = try await started()
        sites.stepsAnswer(.success(.signedIn(picture: SamplePicture.signedIn)))
        await setUp.yesToName()
        setUp.userName = "anna"
        setUp.password = "made-up-pw"
        await setUp.signIn()
        Snapshot.assert(steps(setUp), named: "SiteSignedIn", padding: 0)
    }
}
