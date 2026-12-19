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

    /// The reply's heading is read as a heading of its own; the text after it is not part of that heading.
    func testAReplyStartingWithAHeadingIsNotOneHeading() {
        let found = spoken(at: .large)
        XCTAssertEqual(found.filter(\.isHeader).map(\.label), ["Recipe"], "\(found)")
    }
}
