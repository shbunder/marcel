import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// MAR-8: the card of a connection Marcel offers names it; "Connect" opens the app's own sign-in for it, so the card
/// never asks for a password; after the sign-in the card shows it is on.
@MainActor
final class ConnectionOfferCardTests: XCTestCase {
    private var client: HandConnections!
    private var model: ConnectionsModel!

    private let offer = ConnectionOffer(connection: "vault", name: "Vault")
    private let secret = "s3cret-pa55-for-the-card"

    override func setUp() async throws {
        client = HandConnections()
        model = ConnectionsModel(client: client, assistantName: "Robin")
    }

    private func card(_ connection: Connection?) -> OfferCard {
        OfferCard(offer, connection: connection, assistant: "Robin")
    }

    // MARK: What it says

    func testTheCardNamesTheConnectionAndOpensItsSignInForm() {
        let card = card(Sample.vault)

        XCTAssertEqual(card.title, "Connect Vault")
        XCTAssertEqual(card.line, "You sign in in the app itself. Robin never sees your password.")
        XCTAssertEqual(card.button, "Connect")
        XCTAssertEqual(card.route, .form("vault"))
        XCTAssertFalse(card.isOn)
    }

    func testBeforeTheListIsLoadedItNamesTheConnectionAsOfferedAndOpensItsPage() {
        let card = card(nil)

        XCTAssertEqual(card.title, "Connect Vault")
        XCTAssertEqual(card.button, "Connect")
        XCTAssertEqual(card.route, .connection("vault"))
    }

    func testTheNameIsTheListsWhenItHasOne() {
        var renamed = Sample.vault
        renamed.name = "Family vault"

        XCTAssertEqual(card(renamed).title, "Connect Family vault")
    }

    func testAConnectionThatIsOnSaysSoAndHasNoButton() {
        let card = card(Sample.make("vault", .on))

        XCTAssertEqual(card.title, "Vault is on")
        XCTAssertEqual(card.line, "Robin can use it from now on.")
        XCTAssertNil(card.button)
        XCTAssertNil(card.route)
        XCTAssertTrue(card.isOn)
    }

    func testAStoppedConnectionIsSignedInToAgain() {
        let card = card(Sample.make("vault", .stopped))

        XCTAssertEqual(card.title, "Sign in to Vault again")
        XCTAssertEqual(card.button, "Sign in again")
        XCTAssertEqual(card.route, .form("vault"))
    }

    func testWithoutAFormItOpensTheConnectionsOwnPage() {
        XCTAssertEqual(card(Sample.make("vault", .off, kind: .oauth)).route, .connection("vault"))
        XCTAssertEqual(card(Sample.make("vault", .stopped, kind: .oauth)).route, .connection("vault"))
        XCTAssertEqual(card(Sample.make("vault", .waitingForOwner)).route, .connection("vault"))
        XCTAssertEqual(card(Sample.make("vault", .unknown("newer"))).route, .connection("vault"))
    }

    func testAConnectionTheMemberCannotHaveHasNoButton() {
        for state in [Connection.State.ownerOnly, .notForChildren] {
            let card = card(Sample.make("vault", state))
            XCTAssertNil(card.button, "\(state)")
            XCTAssertNil(card.route, "\(state)")
            XCTAssertEqual(card.line, "You cannot switch it on yourself.")
        }
    }

    // MARK: Connect, sign in, on

    func testConnectThenSignInThenTheCardShowsItIsOn() async throws {
        client.listIs([Sample.vault])
        await model.load()
        let before = card(model.connection("vault"))
        XCTAssertEqual(before.route, .form("vault"))

        // "Connect" opens the app's own form for the connection: the member types there, not on the card.
        let form = try XCTUnwrap(model.form("vault"))
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.success(Sample.make("vault", .on)))
        await form.send()

        XCTAssertEqual(client.asked, [.list, .signIn("vault", ["username": "ben", "password": secret])])
        let after = card(model.connection("vault"))
        XCTAssertTrue(after.isOn)
        XCTAssertEqual(after.title, "Vault is on")
        XCTAssertNil(after.button)
    }

    func testARefusedSignInLeavesTheCardOffering() async throws {
        client.listIs([Sample.vault])
        await model.load()
        let form = try XCTUnwrap(model.form("vault"))
        form.values = ["username": "ben", "password": secret]
        client.changeAnswers(.failure(.refused("wrong password")))
        await form.send()

        XCTAssertEqual(card(model.connection("vault")).button, "Connect")
    }

    // MARK: Drawn

    func testTheCardIsANameAndAConnectButtonWithNothingToFillIn() {
        var opened = 0
        let view = ConnectionOfferCard(card: card(Sample.vault), look: .standIn) { opened += 1 }

        let elements = VoiceOverTree.elements(of: view)

        XCTAssertTrue(elements.contains { $0.label == "Connect Vault" && $0.isHeader }, "\(elements)")
        let button = try? XCTUnwrap(elements.first { $0.isButton })
        XCTAssertEqual(button?.label, "Connect")
        XCTAssertEqual(button?.hint, "Opens the sign-in in the app")
        XCTAssertTrue(VoiceOverTree.textFields().isEmpty)
        button?.activate()
        XCTAssertEqual(opened, 1)
    }

    func testACardThatIsOnHasNoButton() {
        let view = ConnectionOfferCard(card: card(Sample.make("vault", .on)), look: .standIn) {}

        let elements = VoiceOverTree.elements(of: view)

        XCTAssertTrue(elements.contains { $0.label == "Vault is on" }, "\(elements)")
        XCTAssertFalse(elements.contains(where: \.isButton))
    }

    func testTheFeedDrawsTheCardUnderMarcelsWords() {
        let message = ChatMessage(id: "r", author: .marcel, text: "You can connect it here.", offers: [offer])
        let view = FeedRow(message: message, look: .standIn, assistant: "Robin", connections: model)

        let elements = VoiceOverTree.elements(of: view)

        XCTAssertTrue(elements.contains { $0.label == "Connect Vault" }, "\(elements)")
        XCTAssertTrue(elements.contains { $0.isButton && $0.label == "Connect" }, "\(elements)")
    }

    func testWithoutConnectionScreensTheCardHasNoButton() {
        let message = ChatMessage(id: "r", author: .marcel, text: "", offers: [offer])
        let view = FeedRow(message: message, look: .standIn, assistant: "Robin", connections: nil)

        let elements = VoiceOverTree.elements(of: view)

        XCTAssertTrue(elements.contains { $0.label == "Connect Vault" }, "\(elements)")
        XCTAssertFalse(elements.contains(where: \.isButton))
    }
}
