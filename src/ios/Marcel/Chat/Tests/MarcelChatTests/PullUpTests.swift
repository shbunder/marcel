import XCTest

@testable import MarcelChat

/// Pulling up past the end of the messages opens the side chats (BAR-1): far enough, and only when nothing is loading
/// or arriving, so the pull never starts while an older message loads or a reply comes.
final class PullUpTests: XCTestCase {
    func testAShortPullDoesNotOpenTheSideChats() {
        XCTAssertFalse(PullUp.opens(PullUp.distance - 1, busy: false))
        XCTAssertFalse(PullUp.opens(0, busy: false))
    }

    func testAPullPastTheEndOpensThemWhenNothingIsGoingOn() {
        XCTAssertTrue(PullUp.opens(PullUp.distance, busy: false))
        XCTAssertTrue(PullUp.opens(PullUp.distance * 3, busy: false))
    }

    func testAPullWaitsWhileOlderMessagesLoadOrAReplyArrives() {
        XCTAssertFalse(PullUp.opens(PullUp.distance * 3, busy: true))
    }
}
