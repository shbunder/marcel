import SwiftUI
import XCTest

@testable import PixelKit

/// The colours that follow the member's Marcel (ADR-015): a soft bubble, full-colour buttons with dark text, and
/// neutral everything else.
final class MemberLookTests: XCTestCase {
    private let giraffe = MemberLook.pinkGiraffe

    func testThePinkGiraffeHasTheDecidedTwoColours() {
        XCTAssertEqual(giraffe.main.description, "#e57fab")
        XCTAssertEqual(giraffe.second.description, "#49d1ae")
    }

    func testTheBubbleIsATintOfTheMainColourHalfWayInLightAnd70PercentInDark() {
        // #e57fab half way to snow #faf5f8, and 70% of the way to shadow grey #262425.
        XCTAssertEqual(giraffe.bubble(.light).description, "#f0bad2")
        XCTAssertEqual(giraffe.bubble(.dark).description, "#5f3f4d")
    }

    func testWhatTheMemberTapsTakesTheSecondColourAndMarcelsSignsTheMain() {
        XCTAssertEqual(giraffe.button, giraffe.second, "send, Try again, Do it")
        XCTAssertEqual(giraffe.sign, giraffe.main, "Marcel's own small signs")
        XCTAssertNotEqual(giraffe.button, giraffe.sign)
    }

    func testBubbleAndButtonColoursAreSeparateValues() {
        let look = MemberLook(main: PixelColor(0xE57FAB), second: PixelColor(0x5E807F))
        XCTAssertEqual(look.button, PixelColor(0x5E807F))
        XCTAssertEqual(look.bubble(.light), MemberLook.pinkGiraffe.bubble(.light), "the second colour does not tint the bubble")
    }

    func testTextOnTheBubbleIsDarkInLightModeAndLightInDarkMode() {
        XCTAssertEqual(giraffe.bubbleText(.light), Neutral.shadowGrey)
        XCTAssertEqual(giraffe.bubbleText(.dark), Neutral.snow)
        XCTAssertEqual(giraffe.buttonText, Neutral.shadowGrey, "dark text on the full colour, in both modes")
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
                ("text on the bubble", giraffe.bubbleText(scheme), giraffe.bubble(scheme)),
                ("text on a button", giraffe.buttonText, giraffe.button),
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

    func testEveryScreenReadsOneLookAndUntilAnAvatarIsChosenItIsThePinkGiraffe() {
        XCTAssertEqual(EnvironmentValues().memberLook, .pinkGiraffe)
        var values = EnvironmentValues()
        let chosen = MemberLook(main: PixelColor(0x5E807F), second: PixelColor(0xF6AA1C))
        values.memberLook = chosen
        XCTAssertEqual(values.memberLook, chosen)
    }
}
