import MarcelCore
import SwiftUI
import XCTest

@testable import MarcelChat

/// "Sites Marcel signs in to" (MAR-359): where it shows, adding a site step by step, a kept site that needs the
/// member, forgetting one, and no password left behind.
@MainActor
final class SitesTests: XCTestCase {
    private var client: HandConnections!
    private var sites: HandSites!
    private var model: ConnectionsModel!
    private let secret = "made-up-Pa55word-359"

    override func setUp() async throws {
        client = HandConnections()
        client.listIs([SampleSite.browser, Sample.vault])
        sites = HandSites()
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Brussels")!
        model = ConnectionsModel(client: client, sites: sites, calendar: calendar)
        await model.load()
    }

    private func started(at address: String = "shop.test") async throws -> SiteSetUp {
        let setUp = try XCTUnwrap(model.sites).setUp()
        setUp.address = address
        await setUp.look()
        return setUp
    }

    // MARK: Where it shows

    func testOnlyAConnectionThatSaysSitesShowsThem() {
        XCTAssertNotNil(model.sitesShown("browser"))
        XCTAssertNil(model.sitesShown("vault"))
        XCTAssertNil(ConnectionsModel(client: client).sitesShown("browser"), "no sites client, no section")
    }

    func testAChildSeesNoSectionAtAll() async throws {
        sites.listFails(.adultsOnly)
        let shown = try XCTUnwrap(model.sites)

        await shown.load()

        XCTAssertEqual(shown.phase, .notForYou)
    }

    func testTheListShowsEachSitesState() async throws {
        sites.listIs(SampleSite.all)
        let shown = try XCTUnwrap(model.sites)
        await shown.load()

        XCTAssertEqual(shown.title, "Sites Marcel signs in to")
        XCTAssertEqual(shown.rows.map(\.state), [
            nil,
            "The password did not work. Type it again.",
            "No new password until 29 December 15:30.",
            "Your password stands on a page of tickets.test. If the site shows it, change it there, then type it again.",
            "energy.test asks for a code.",
        ])
        XCTAssertEqual(shown.rows.map(\.asks), [.nothing, .password, .nothing, .password, .code])
        XCTAssertEqual(shown.rows.map(\.userName).first, "anna@example.com")
    }

    func testAnotherAssistantsNameIsUsed() async throws {
        model.assistantName = "Juno"
        let shown = try XCTUnwrap(model.sites)
        XCTAssertEqual(shown.title, "Sites Juno signs in to")
        XCTAssertTrue(shown.setUp().whatSigningInGives[0].hasPrefix("What Juno sees"))
    }

    // MARK: Adding a site

    func testAnAddressWithoutSchemeIsLookedAtOverHTTPS() async throws {
        let setUp = try await started(at: "  shop.test ")

        XCTAssertEqual(sites.asked, [.look("https://shop.test")])
        XCTAssertEqual(setUp.step, .name(SiteName(name: "login.shop.test"), picture: SamplePicture.page, first: true))
    }

    func testTheWholeWayWithASecondNameAndACode() async throws {
        let setUp = try await started()
        sites.stepsAnswer(.success(.name(SiteName(name: "auth.shop.test"))), .success(.code),
                          .success(.signedIn(picture: SamplePicture.signedIn)))
        sites.listIs([SampleSite.ready])

        await setUp.yesToName()
        XCTAssertEqual(setUp.step, .signIn(SiteName(name: "login.shop.test")))
        XCTAssertEqual(setUp.title, "Your sign-in at login.shop.test")
        XCTAssertFalse(setUp.canSignIn)
        setUp.userName = "anna@example.com"
        setUp.password = secret
        await setUp.signIn()
        XCTAssertEqual(setUp.password, "", "the password left the field")
        XCTAssertEqual(setUp.step, .name(SiteName(name: "auth.shop.test"), picture: nil, first: false))
        XCTAssertEqual(setUp.question(first: false), "Your password will also be used at")
        await setUp.yesToName()
        XCTAssertEqual(setUp.step, .code)
        XCTAssertEqual(setUp.codeLine,
                       "shop.test asks for a code: the one it sent you by mail or text message, or the one in your app.")
        setUp.code = " 123456 "
        await setUp.sendCode()
        XCTAssertEqual(setUp.step, .signedIn(picture: SamplePicture.signedIn))
        await setUp.signedIn(true)

        XCTAssertEqual(setUp.step, .finished(kept: true))
        XCTAssertEqual(setUp.finishedTitle, "Marcel can sign in at shop.test")
        XCTAssertEqual(model.sites?.sites, [SampleSite.ready], "the list shows the kept site at once")
        XCTAssertEqual(sites.asked, [
            .look("https://shop.test"),
            .signIn("s1", name: "login.shop.test", userName: "anna@example.com", password: secret),
            .confirm("s1", name: "auth.shop.test"),
            .code("s1", "123456"),
            .done("s1", true),
        ])
    }

    func testNoOnThePictureKeepsNothing() async throws {
        let setUp = try await started()
        sites.stepsAnswer(.success(.signedIn(picture: SamplePicture.signedIn)))
        await setUp.yesToName()
        setUp.userName = "anna"
        setUp.password = secret
        await setUp.signIn()

        await setUp.signedIn(false)

        XCTAssertEqual(setUp.step, .finished(kept: false))
        XCTAssertEqual(setUp.finishedTitle, "shop.test was not kept")
        XCTAssertEqual(sites.asked.last, .done("s1", false))
    }

    func testNoToTheNameClosesTheSetUpAndSendsNoPassword() async throws {
        let setUp = try await started()

        await setUp.noToName()

        XCTAssertEqual(setUp.step, .address)
        XCTAssertEqual(sites.asked, [.look("https://shop.test"), .cancel("s1")])
    }

    func testLeavingCancelsTheSetUpOnce() async throws {
        let setUp = try await started()
        await setUp.cancel()
        await setUp.cancel()
        XCTAssertEqual(sites.asked.filter { $0 == .cancel("s1") }.count, 1)
    }

    func testTheNameQuestionInformsOnceAndAsksNothingAboutTheKindOfSite() async throws {
        let setUp = try await started()

        XCTAssertEqual(setUp.question(first: true), "Your password will be used only at")
        XCTAssertEqual(setUp.isThatRight, "Is that right?")
        XCTAssertEqual(setUp.whatSigningInGives, [
            "What Marcel sees on the pages once signed in goes to the maker of its AI, as a message does.",
            "A mailbox, or an account that opens other accounts, gives Marcel access to more than this one site.",
            "Use a password you use nowhere else.",
            "Whoever runs your family's Marcel at home can technically read kept passwords.",
            "The site may mail you about a new sign-in.",
        ])
        let all = setUp.whatSigningInGives.joined(separator: " ").lowercased()
        for asked in ["bank", "doctor", "government", "do not add"] {
            XCTAssertFalse(all.contains(asked), "the screen speaks of \(asked)")
        }
    }

    func testAForeignNameIsWarnedAbout() async throws {
        sites.lookAnswers(.success(SiteLook(setUp: "s1", name: SiteName(name: "xn--shp-5qa.test", shownName: "shöp.test",
                                                                          foreign: true))))
        let setUp = try await started()

        guard case .name(let name, _, _) = setUp.step else { return XCTFail("\(setUp.step)") }
        XCTAssertTrue(name.foreign)
        XCTAssertEqual(name.shownName, "shöp.test")
        sites.stepsAnswer(.success(.code))
        await setUp.yesToName()
        setUp.userName = "anna"
        setUp.password = secret
        await setUp.signIn()
        XCTAssertEqual(sites.asked.last, .signIn("s1", name: "xn--shp-5qa.test", userName: "anna", password: secret),
                       "the name sent is the site's own form of the one the member said yes to")
    }

    func testNoSignInPageAsksForTheSignInPagesAddress() async throws {
        sites.lookAnswers(.failure(.refused(why: "no-sign-in-page", sentence: "No sign-in page.")))
        let setUp = try await started()

        XCTAssertEqual(setUp.step, .address)
        XCTAssertTrue(setUp.asksSignInPage)
        XCTAssertEqual(setUp.addressLabel, "Address of the sign-in page")
        XCTAssertEqual(setUp.warning, "No sign-in page was found there. Type the address of the sign-in page itself.")

        sites.lookAnswers(.success(HandSites.look))
        setUp.address = "https://shop.test/login"
        await setUp.look()
        XCTAssertEqual(sites.asked.last, .look("https://shop.test/login"))
        XCTAssertFalse(setUp.asksSignInPage)
    }

    func testAWeakPasswordStaysOnTheFormEmptied() async throws {
        let setUp = try await started()
        sites.stepsAnswer(.failure(.refused(why: "weak-password", sentence: "Too weak.")))
        await setUp.yesToName()
        setUp.userName = "anna"
        setUp.password = "12345"

        await setUp.signIn()

        XCTAssertEqual(setUp.step, .signIn(SiteName(name: "login.shop.test")))
        XCTAssertEqual(setUp.password, "")
        XCTAssertEqual(setUp.userName, "anna")
        XCTAssertEqual(setUp.warning, SitesError.words("weak-password"))
    }

    func testAnUnknownRefusalShowsTheServersSentenceAndTooLateStartsAgain() async throws {
        let setUp = try await started()
        sites.stepsAnswer(.failure(.refused(why: "brand-new", sentence: "Something new happened.")),
                          .failure(.refused(why: "too-late", sentence: "Closed.")))
        await setUp.yesToName()
        setUp.userName = "anna"
        setUp.password = secret
        await setUp.signIn()
        XCTAssertEqual(setUp.warning, "Something new happened.")

        setUp.password = secret
        await setUp.signIn()
        XCTAssertEqual(setUp.step, .address)
        XCTAssertEqual(setUp.warning, "This took too long and was closed. Start again.")
    }

    func testAChildWhoTriesAnywayIsTurnedBack() async throws {
        sites.lookAnswers(.failure(.adultsOnly))
        let setUp = try await started()

        XCTAssertEqual(setUp.step, .address)
        XCTAssertEqual(setUp.warning, "Only the adults of the family can add sites.")
        XCTAssertEqual(model.sites?.phase, .notForYou)
    }

    func testASignedOutPhoneGoesBackToTheWelcomeScreen() async throws {
        sites.lookAnswers(.failure(.signedOut))
        _ = try await started()
        XCTAssertTrue(model.signedOut)
    }

    // MARK: A kept site

    func testAPasswordTypedAgainIsSentAndTheFieldEmptied() async throws {
        sites.listIs([SampleSite.typeAgain])
        let shown = try XCTUnwrap(model.sites)
        await shown.load()
        sites.siteAnswers(.success(Site(id: "a2", name: "parcels.test", userName: "anna", state: .ready)))
        var field = secret

        let went = await shown.typeAgain("a2") { defer { field = "" }; return field }

        XCTAssertTrue(went)
        XCTAssertEqual(field, "")
        XCTAssertEqual(sites.asked.last, .password("a2", secret))
        XCTAssertEqual(shown.rows.first?.state, nil)
    }

    func testACodeForAKeptSite() async throws {
        sites.listIs([SampleSite.code])
        let shown = try XCTUnwrap(model.sites)
        await shown.load()
        sites.siteAnswers(.failure(.refused(why: "wrong-code", sentence: "Wrong.")))

        let went = await shown.code("a5") { "000000" }

        XCTAssertFalse(went)
        XCTAssertEqual(sites.asked.last, .siteCode("a5", "000000"))
        XCTAssertEqual(shown.problems["a5"], "That code did not work. Type the newest one.")
    }

    func testForgettingSaysTheMemberStaysSignedInAtTheSite() async throws {
        sites.listIs([SampleSite.ready])
        let shown = try XCTUnwrap(model.sites)
        await shown.load()
        let row = try XCTUnwrap(shown.rows.first)

        XCTAssertEqual(shown.forgetQuestion(row), "Forget shop.test?")
        XCTAssertEqual(shown.forgetNote(row), """
            Marcel forgets the password and the session. You stay signed in at shop.test until you sign out there, \
            with its own "sign out everywhere".
            """)
        sites.listIs([])
        await shown.forget("a1")
        XCTAssertEqual(sites.asked.last, .forget("a1"))
        XCTAssertEqual(shown.rows, [])
    }

    // MARK: No password left behind

    func testNoPasswordIsLeftInAnyModelOrStoredSettingAfterSending() async throws {
        let setUp = try await started()
        sites.stepsAnswer(.success(.signedIn(picture: SamplePicture.signedIn)))
        await setUp.yesToName()
        setUp.userName = "anna"
        setUp.password = secret
        XCTAssertTrue(SignInFormTests.holds(setUp, secret, ignoring: [sites]), "the check finds a password that is there")

        await setUp.signIn()
        await setUp.signedIn(true)

        for (name, thing) in [("set-up", setUp as Any), ("sites", model.sites as Any), ("connections", model as Any)] {
            XCTAssertFalse(SignInFormTests.holds(thing, secret, ignoring: [sites, client]), "the \(name) holds it")
        }
        let stored = UserDefaults.standard.dictionaryRepresentation().values.map { "\($0)" }
        XCTAssertFalse(stored.contains { $0.contains(secret) }, "a stored setting holds the password")
    }

    func testNoPasswordIsLeftAfterARefusalOrOutOfReachEither() async throws {
        for error in [SitesError.refused(why: "cannot-sign-in", sentence: "No."), .outOfReach, .unexpected(500)] {
            let setUp = try await started()
            sites.stepsAnswer(.failure(error))
            await setUp.yesToName()
            setUp.userName = "anna"
            setUp.password = secret

            await setUp.signIn()

            XCTAssertFalse(SignInFormTests.holds(setUp, secret, ignoring: [sites]), "\(error)")
        }
    }

    func testThePasswordFieldOffersThePhonesSavedPasswords() throws {
        let source = try String(contentsOf: URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appending(path: "Sources/MarcelChat/Connections/SitesScreens.swift"), encoding: .utf8)
        for wanted in [".textContentType(.password)", "case .userName: .username", "case .code: .oneTimeCode",
                       ".autocorrectionDisabled()", ".textInputAutocapitalization(.never)", "SecureField("] {
            XCTAssertTrue(source.contains(wanted), wanted)
        }
    }
}
