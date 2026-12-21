import MarcelCore
import SwiftUI
import XCTest

@testable import MarcelChat

/// What VoiceOver reads of a Marcel reply (MAR-104): each table row once, at every text size, and a reply that starts
/// with a heading is not one long heading.
@MainActor
final class ReplySpokenTextTests: XCTestCase {
    private let reply = """
    ## Recipe

    Sugar and lemon, for two.

    | Who | How many | Topping |
    |---|---|---|
    | Nora | 3 | sugar and a little lemon |
    | Grandpa Jos | 2 | honey |
    """
    private let row = "Who: Nora, How many: 3, Topping: sugar and a little lemon"

    private func spoken(at size: DynamicTypeSize) -> [VoiceOverTree.Element] {
        VoiceOverTree.elements(of: MarcelReply(text: reply, work: nil, jobLines: []).environment(\.dynamicTypeSize, size))
    }

    /// Each table row is read once, at the normal text size and at the largest, where a row is a card.
    func testEachTableRowIsReadOnceAtEveryTextSize() {
        for size in [DynamicTypeSize.large, .accessibility3] {
            let found = spoken(at: size)
            XCTAssertEqual(found.filter { $0.label == row }.count, 1, "\(size): \(found)")
            XCTAssertFalse(found.contains { $0.label.components(separatedBy: "Who:").count > 2 }, "\(size): \(found)")
        }
    }

    /// A link in a reply is an action of the paragraph that holds it, named "Open <link>" (MAR-104 review), not of the
    /// whole reply: the member finds it on the sentence it belongs to.
    func testEachLinkIsAnActionOfTheParagraphThatHoldsIt() {
        let text = "Read [the guide](https://example.com/guide) first.\n\nThen tidy up."
        let found = VoiceOverTree.elements(of: MarcelReply(text: text, work: nil, jobLines: []))
        let paragraph = found.first { $0.label.hasPrefix("Read the guide") }
        // Copy and Share (MAR-140) are on every part too; the link's own action is the one that names a link.
        XCTAssertEqual(Set(paragraph?.actions ?? []), ["Open the guide", "Copy", "Share"], "\(found)")
        XCTAssertEqual(found.filter { $0.actions.contains { $0.hasPrefix("Open") } }.count, 1,
                       "\(found.map { ($0.label, $0.actions) })")
    }

    /// A link in a table cell is offered on its row, which is the one element VoiceOver reads for it (MAR-179: "Bins"
    /// was not offered), at every text size.
    func testALinkInATableCellIsOfferedOnItsRowAtEveryTextSize() {
        let text = "| Day | Task |\n|---|---|\n| Monday | [Bins](https://example.com/bins) |"
        for size in [DynamicTypeSize.large, .accessibility3] {
            let found = VoiceOverTree.elements(of: MarcelReply(text: text, work: nil, jobLines: []).environment(\.dynamicTypeSize, size))
            let bins = found.first { $0.label == "Day: Monday, Task: Bins" }
            XCTAssertEqual(Set(bins?.actions ?? []), ["Open Bins", "Copy", "Share"], "\(size): \(found)")
        }
    }

    /// The reply's heading is read as a heading of its own; the text after it is not part of that heading.
    func testAReplyStartingWithAHeadingIsNotOneHeading() {
        let found = spoken(at: .large)
        XCTAssertEqual(found.filter(\.isHeader).map(\.label), ["Recipe"], "\(found)")
    }
}
