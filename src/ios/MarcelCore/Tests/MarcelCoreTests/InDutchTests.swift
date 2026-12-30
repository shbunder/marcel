import Foundation
import XCTest

@testable import MarcelCore

/// MAR-250: on a phone set to Dutch, what MarcelCore says comes in Dutch, and marcel-agent is told so. Runs only in
/// Dutch (`make -C src/ios test-dutch`, which runs it as on a phone set to Dutch); in English it skips.
final class InDutchTests: XCTestCase {
    override func setUpWithError() throws {
        try XCTSkipUnless(Locale.preferredLanguages.first?.hasPrefix("nl") == true, "runs only on a phone set to Dutch")
    }

    func testTheAppShowsDutchAndTellsTheServer() async throws {
        XCTAssertEqual(AppLanguage.current, "nl")
        let server = StubServer()
        server.on("POST /pair", .status(200, #"{"token": "t"}"#))
        _ = try await BackendPairingService(session: server.session)
            .answer(for: PairingLink("https://marcel.example.org/pair#code"))
        XCTAssertEqual(server.requests.first?.headers["Accept-Language"], "nl")
    }

    func testPairingSaysWhatWentWrongInDutch() {
        XCTAssertEqual(PairingError.linkNoLongerWorks.errorDescription, "Deze link werkt niet meer. Vraag een nieuwe.")
        XCTAssertEqual(PairingError.refused(503).errorDescription,
                       "De server van Marcel kon deze telefoon niet koppelen (fout 503). Probeer het later opnieuw.")
        XCTAssertEqual(PairingLinkError.notAPairingLink.errorDescription, """
            Dat is geen koppellink van Marcel. Een link ziet eruit als https://…/pair#… en komt van wie Marcel thuis \
            beheert.
            """)
        XCTAssertTrue(PairingLinkError.notSafe.errorDescription?.hasPrefix("Deze link begint met http://") == true)
    }

    func testAFailedMessageSaysWhyInDutchWithTheAssistantsName() {
        XCTAssertEqual(TransportError.notDelivered.sentence(assistant: "Juno"), "Dit bericht is niet bij Juno aangekomen.")
        XCTAssertEqual(TransportError.lost.sentence(assistant: "Juno"),
                       "De verbinding viel weg en het antwoord van Juno ging verloren.")
        XCTAssertEqual(TransportError.unreachable.sentence(assistant: "Juno"),
                       "Juno is onbereikbaar. Kijk of deze telefoon online is en probeer het opnieuw.")
        // An error code stays plain digits: no "1.234".
        XCTAssertEqual(TransportError.refused(1234).sentence(assistant: "Juno"),
                       "De server van Marcel kon dit niet aannemen (fout 1234).")
        XCTAssertEqual(ConnectionsError.outOfReach.sentence,
                       "De Marcel van je gezin thuis is onbereikbaar. Probeer het zo meteen opnieuw.")
    }

    func testTheKeychainsRefusalIsInDutch() {
        XCTAssertEqual(KeychainError(status: -34018).errorDescription, """
            De sleutelhanger van de telefoon wilde de aanmelding niet bewaren (fout -34018). Start de app opnieuw en \
            koppel nog eens.
            """)
    }

    func testTheStepsLineIsInDutchWithOneStepAndWithMore() {
        let start = Date(timeIntervalSince1970: 0)
        let one = Work(steps: ["weather"], started: start, finished: start + 6)
        XCTAssertEqual(one.line(now: start + 6), "Klaar na 6 s · 1 stap")
        let two = Work(steps: ["weather", "calendar"], started: start, finished: nil)
        XCTAssertEqual(two.line(now: start + 80), "Bezig · 1 min 20 s · 2 stappen")
    }

    func testEveryDutchTextInTheCatalogIsWhatTheAppShows() throws {
        let dutch = try XCTUnwrap(Bundle.module(for: "nl"), "the package has no Dutch")
        let table = try XCTUnwrap(NSDictionary(contentsOf: dutch.url(forResource: "Localizable", withExtension: "strings")!)
            as? [String: String])
        XCTAssertFalse(table.isEmpty)
        for (key, value) in table {
            XCTAssertEqual(String(localized: String.LocalizationValue(key), bundle: MarcelCoreBundle.bundle), value, key)
        }
    }
}

private extension Bundle {
    /// MarcelCore's own catalog in one language.
    static func module(for language: String) -> Bundle? {
        MarcelCoreBundle.bundle.path(forResource: language, ofType: "lproj").flatMap(Bundle.init(path:))
    }
}
