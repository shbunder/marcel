import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelWidget

/// The home-screen widget: the member's avatar in its colours, "Ask <name>", and where a tap goes (APP-WIDGET).
@MainActor
final class AskWidgetTests: XCTestCase {
    private let juno = WidgetCard(name: "Juno", avatar: "frog")

    func testItAsksTheAssistantByName() {
        XCTAssertEqual(AskWidget.title(juno), "Ask Juno")
    }

    func testAPhoneWithoutACardAsksMarcel() {
        XCTAssertEqual(AskWidget.title(nil), "Ask Marcel")
        XCTAssertTrue(AskWidget.look(nil).isStandIn)
    }

    func testItDrawsTheMembersAvatar() {
        XCTAssertEqual(AskWidget.look(juno), AvatarLook(code: "frog"))
        XCTAssertTrue(AskWidget.look(WidgetCard(name: "Juno", avatar: "dodo")).isStandIn, "an unknown code: stand-in")
    }

    func testItFollowsARenameAndANewLook() {
        let renamed = WidgetCard(name: "Pip", avatar: "owl")
        XCTAssertEqual(AskWidget.title(renamed), "Ask Pip")
        XCTAssertEqual(AskWidget.look(renamed).code, "owl")
        XCTAssertNotEqual(AskWidget.background(renamed, .light), AskWidget.background(juno, .light))
    }

    func testItsBackgroundIsTheMembersBubbleColour() {
        let frog = AvatarLook(code: "frog")!
        let look = MemberLook(main: PixelColor(frog.main), second: PixelColor(frog.second))
        XCTAssertEqual(AskWidget.background(juno, .light), look.bubble(.light).color)
        XCTAssertEqual(AskWidget.background(juno, .dark), look.bubble(.dark).color)
    }

    func testATapOpensTheConversation() {
        XCTAssertEqual(AskWidget.url.absoluteString, "marcel://conversation")
    }

    func testTheWordsReadWellOnTheBackground() {
        for card in [juno, WidgetCard(name: "Marcel")] + AvatarLook.readyMade.joined().map({
            WidgetCard(name: "X", avatar: $0.code)
        }) {
            for scheme in [ColorScheme.light, .dark] {
                let look = AskWidget.look(card).memberLook
                let ratio = Neutral.text(scheme).contrast(with: look.bubble(scheme))
                XCTAssertGreaterThanOrEqual(ratio, 4.5, "\(card.avatar ?? "stand-in") \(scheme)")
            }
        }
    }

    // MARK: Pictures

    func testTheWidgetLightAndDark() {
        Snapshot.assert(AskWidgetPreview(card: juno), named: "AskWidget", variants: [.light, .dark],
                        width: AskWidgetPreview.side + 32)
    }

    func testTheWidgetOfAPhoneWithoutACard() {
        Snapshot.assert(AskWidgetPreview(card: nil), named: "AskWidgetStandIn", variants: [.light, .dark],
                        width: AskWidgetPreview.side + 32)
    }

    func testALongNameStaysInTheBox() {
        Snapshot.assert(AskWidgetPreview(card: WidgetCard(name: "Bartholomew the Third of Ghent", avatar: "owl")),
                        named: "AskWidgetLongName", variants: [.light, .dark], width: AskWidgetPreview.side + 32)
    }
}
