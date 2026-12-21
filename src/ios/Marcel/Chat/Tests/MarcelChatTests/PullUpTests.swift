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

    /// A pull that began while older messages or a reply were coming in does not open the list, even if they are done
    /// when it is let go: the pull never started (BAR-1).
    func testAPullThatStartedWhileSomethingLoadedDoesNotOpenWhenItEnds() {
        XCTAssertFalse(PullUp.opens(PullUp.distance * 3, busy: false, startedBusy: true))
    }

    /// A short conversation rests with its top margin above the list's top: the list is not at 0 there, so the pull is
    /// measured from where it rests, not from 0 (BAR-1, the journey's short conversation).
    func testAShortConversationAtRestIsNotPulled() {
        XCTAssertEqual(PullUp.past(offset: -121, contentHeight: 300, containerHeight: 852, top: 121, bottom: 90), 0)
    }

    func testAShortConversationPulledUpCountsFromWhereItRests() {
        XCTAssertEqual(PullUp.past(offset: -41, contentHeight: 300, containerHeight: 852, top: 121, bottom: 90), 80)
    }

    func testALongConversationIsPulledFromItsEnd() {
        // The end is content + bottom inset - container: 2000 + 90 - 800 = 1290.
        XCTAssertEqual(PullUp.past(offset: 1290, contentHeight: 2000, containerHeight: 800, top: 121, bottom: 90), 0)
        XCTAssertEqual(PullUp.past(offset: 1360, contentHeight: 2000, containerHeight: 800, top: 121, bottom: 90), 70)
    }
}
