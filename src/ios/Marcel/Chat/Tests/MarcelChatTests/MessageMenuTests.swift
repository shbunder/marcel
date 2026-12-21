import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// Copy and Share on a message (MAR-140): the text they take, the VoiceOver actions that offer them, and that the
/// links in an answer still act.
@MainActor
final class MessageMenuTests: XCTestCase {
    private let answer = """
    ## Week plan

    - Bins on Monday
    - Post the letter

    | Day | Task |
    |---|---|
    | Monday | Bins |
    | Tuesday | [Post the letter](https://example.com/post) |

    Read [the council](https://example.com/council) first.
    """

    /// The whole answer as a person reads it: no Markdown signs, a list as lines, a table as one line a row, a link with
    /// its address.
    func testTheCopiedAnswerReadsAsAPersonWouldRead() {
        XCTAssertEqual(MessageCopy.reply(text: answer, jobLines: []), """
        Week plan

        • Bins on Monday
        • Post the letter

        Day: Monday, Task: Bins
        Day: Tuesday, Task: Post the letter (https://example.com/post)

        Read the council (https://example.com/council) first.
        """)
    }

    /// The job lines the backend wrote under an answer come after it, as lines of their own.
    func testTheJobLinesComeAfterTheAnswer() {
        XCTAssertEqual(MessageCopy.reply(text: "Done.", jobLines: ["Job added: every Monday at 08:00."]),
                       "Done.\n\nJob added: every Monday at 08:00.")
    }

    /// Each part of a reply offers Copy and Share, so VoiceOver offers them wherever it stands on the answer.
    func testEachPartOfAnswerOffersCopyAndShare() {
        let found = VoiceOverTree.elements(of: MarcelReply(text: answer, work: nil, jobLines: []))
        for label in ["Week plan", "Day: Monday, Task: Bins"] {
            XCTAssertEqual(Set(found.first { $0.label == label }?.actions ?? []), ["Copy", "Share"], "\(found)")
        }
    }

    /// An answer still arriving offers neither: the menu waits until it is complete, so Share never sends half of it.
    func testAnAnswerStillArrivingOffersNeitherCopyNorShare() {
        let found = VoiceOverTree.elements(of: MarcelReply(text: answer, work: nil, jobLines: [], isArriving: true))
        XCTAssertFalse(found.isEmpty)
        XCTAssertFalse(found.contains { $0.actions.contains("Copy") || $0.actions.contains("Share") }, "\(found)")
    }

    /// The member's own message offers the same two, on its one element.
    func testAMembersMessageOffersCopyAndShare() {
        let found = VoiceOverTree.elements(of: UserBubble(text: "Can you check the bins?", look: .pinkGiraffe))
        XCTAssertEqual(found.map(\.label), ["You said: Can you check the bins?"], "\(found)")
        XCTAssertEqual(Set(found.first?.actions ?? []), ["Copy", "Share"], "\(found)")
    }

    /// A link in an answer keeps its own "Open" action next to Copy and Share, and its address goes with its words
    /// when the answer is copied.
    func testALinkStillOpensAndItsAddressIsCopied() {
        let found = VoiceOverTree.elements(of: MarcelReply(text: answer, work: nil, jobLines: []))
        let council = found.first { $0.label.hasPrefix("Read the council") }
        XCTAssertEqual(Set(council?.actions ?? []), ["Open the council", "Copy", "Share"], "\(found)")
        XCTAssertTrue(MessageCopy.reply(text: answer, jobLines: [])
            .contains("Read the council (https://example.com/council) first."))
    }
}
