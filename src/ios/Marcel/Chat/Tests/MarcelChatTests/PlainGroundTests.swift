import XCTest

@testable import MarcelChat

/// The ground behind the avatar at the top of the conversation (APP-4c, ADR-025): plain, no blur, and messages fade out
/// just under it.
final class PlainGroundTests: XCTestCase {
    /// The fade is as tall as the room above the first message, so the oldest message, scrolled to the top, is not faded.
    func testTheFadeIsAsTallAsTheRoomAboveTheFirstMessage() {
        XCTAssertEqual(PlainGround.fade, FeedMetrics.inset)
    }

}
