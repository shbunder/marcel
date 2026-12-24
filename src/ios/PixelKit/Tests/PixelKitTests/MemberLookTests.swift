import SwiftUI
import XCTest

@testable import PixelKit

/// The colours that follow the member's Marcel (ADR-015): a soft bubble, full-colour buttons with dark text, and
/// neutral everything else.
final class MemberLookTests: XCTestCase {
    private let standIn = MemberLook.standIn

    func testTheStandInHasTheIconsTwoColours() {
        XCTAssertEqual(standIn.main.description, "#ebc141")
        XCTAssertEqual(standIn.second.description, "#8faffc")
    }

    func testTheBubbleIsATintOfTheMainColourHalfWayInLightAnd70PercentInDark() {
        // #ebc141 half way to snow #faf5f8, and 70% of the way to shadow grey #262425.
        XCTAssertEqual(standIn.bubble(.light).description, "#f3db9d")
        XCTAssertEqual(standIn.bubble(.dark).description, "#61532d")
    }

    func testWhatTheMemberTapsTakesTheSecondColourAndMarcelsSignsTheMain() {
        XCTAssertEqual(standIn.button, standIn.second, "send, Try again, Do it")
        XCTAssertEqual(standIn.sign, standIn.main, "Marcel's own small signs")
        XCTAssertNotEqual(standIn.button, standIn.sign)
    }

    func testBubbleAndButtonColoursAreSeparateValues() {
        let look = MemberLook(main: PixelColor(0xEBC141), second: PixelColor(0x5E807F))
        XCTAssertEqual(look.button, PixelColor(0x5E807F))
        XCTAssertEqual(look.bubble(.light), MemberLook.standIn.bubble(.light), "the second colour does not tint the bubble")
    }

    func testTextOnTheBubbleIsDarkInLightModeAndLightInDarkMode() {
        XCTAssertEqual(standIn.bubbleText(.light), Neutral.shadowGrey)
        XCTAssertEqual(standIn.bubbleText(.dark), Neutral.snow)
        XCTAssertEqual(standIn.buttonText, Neutral.shadowGrey, "dark text on the full colour, in both modes")
    }

    func testTheNeutralsAreTheBrandOnes() {
        XCTAssertEqual(Neutral.background(.light).description, "#faf5f8")
        XCTAssertEqual(Neutral.background(.dark).description, "#262425")
        XCTAssertEqual(Neutral.text(.light), Neutral.shadowGrey)
        XCTAssertEqual(Neutral.text(.dark), Neutral.snow)
    }

    func testTheTextFieldIsAShadeOfTheBackgroundWithoutAFrame() {
        // 6% of the way to the text colour: enough to see where to type, no border needed.
        XCTAssertEqual(Neutral.field(.light).description, "#ede8eb")
        XCTAssertEqual(Neutral.field(.dark).description, "#333132")
        for scheme in [ColorScheme.light, .dark] {
            XCTAssertGreaterThanOrEqual(Neutral.text(scheme).contrast(with: Neutral.field(scheme)), 4.5)
            XCTAssertGreaterThanOrEqual(Neutral.quiet(scheme).contrast(with: Neutral.field(scheme)), 4.5,
                                        "the placeholder in the field")
        }
    }

    func testEveryTextOnTheConversationScreenReachesAA() {
        for scheme in [ColorScheme.light, .dark] {
            let pairs: [(String, PixelColor, PixelColor)] = [
                ("text on background", Neutral.text(scheme), Neutral.background(scheme)),
                ("quiet text on background", Neutral.quiet(scheme), Neutral.background(scheme)),
                ("text on the bubble", standIn.bubbleText(scheme), standIn.bubble(scheme)),
                ("text on a button", standIn.buttonText, standIn.button),
            ]
            for (name, text, ground) in pairs {
                let ratio = text.contrast(with: ground)
                XCTAssertGreaterThanOrEqual(ratio, 4.5, "\(scheme): \(name) is \(String(format: "%.2f", ratio)):1")
            }
        }
    }

    func testALinkInMarcelsReplyIsUnderlinedInTheTextColourNotRose() throws {
        // One colour pops per screen (ADR-015), and it is the member's; a link is told apart by its underline.
        let url = try XCTUnwrap(URL(string: "https://example.org"))
        for palette in [ChatPalette.light, .dark] {
            let text = ChatMarkdownBody.attributed([.init("the offers", link: url)], palette: palette)
            let run = try XCTUnwrap(text.runs.first)
            XCTAssertEqual(run.foregroundColor, palette.ink.color)
            XCTAssertEqual(run.underlineStyle, .single)
            XCTAssertEqual(run.link, url)
        }
    }

    func testEveryScreenReadsOneLookAndUntilAnAvatarIsChosenItIsTheStandIn() {
        XCTAssertEqual(EnvironmentValues().memberLook, .standIn)
        var values = EnvironmentValues()
        let chosen = MemberLook(main: PixelColor(0x5E807F), second: PixelColor(0xF6AA1C))
        values.memberLook = chosen
        XCTAssertEqual(values.memberLook, chosen)
    }
}
