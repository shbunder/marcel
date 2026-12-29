import SwiftUI
import XCTest

@testable import MarcelChat

/// A downward drag puts the keyboard away, also in a short conversation that cannot scroll (BAR-1, ADR-025): the bar comes
/// back, so the member is never without it.
final class KeyboardDragTests: XCTestCase {
    func testADownwardDragClosesTheKeyboard() {
        XCTAssertTrue(KeyboardDrag.closes(CGSize(width: 0, height: KeyboardDrag.distance)))
        XCTAssertTrue(KeyboardDrag.closes(CGSize(width: 12, height: 200)))
    }

    func testASmallDragDoesNotCloseIt() {
        XCTAssertFalse(KeyboardDrag.closes(CGSize(width: 0, height: KeyboardDrag.distance - 1)))
    }

    func testASidewaysOrUpwardDragDoesNotCloseIt() {
        XCTAssertFalse(KeyboardDrag.closes(CGSize(width: 200, height: 10)))
        XCTAssertFalse(KeyboardDrag.closes(CGSize(width: 0, height: -200)))
    }
}
