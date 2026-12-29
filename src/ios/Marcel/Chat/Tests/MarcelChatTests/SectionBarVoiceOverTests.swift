import SwiftUI
import XCTest

@testable import MarcelChat

/// What VoiceOver reads on the bar under the message box (BAR-1, ADR-025): each place is one button, and only the place
/// the member is in says "selected".
@MainActor
final class SectionBarVoiceOverTests: XCTestCase {
    private func bar(_ section: ChatSection) -> [VoiceOverTree.Element] {
        VoiceOverTree.elements(of: BarHost(start: section))
    }

    func testOnlyTheChosenPlaceIsSelected() {
        let onConversation = bar(.conversation)
        XCTAssertEqual(onConversation.filter(\.isSelected).map(\.label), ["Conversation"], "\(onConversation)")
        XCTAssertEqual(onConversation.filter(\.isButton).map(\.label), ["Conversation", "Side chats"], "\(onConversation)")

        let onSides = bar(.sides)
        XCTAssertEqual(onSides.filter(\.isSelected).map(\.label), ["Side chats"], "\(onSides)")
    }
}

/// The bar with its own place, for the tree of one view.
private struct BarHost: View {
    @State var start: ChatSection

    var body: some View {
        SectionBar(section: $start)
    }
}
