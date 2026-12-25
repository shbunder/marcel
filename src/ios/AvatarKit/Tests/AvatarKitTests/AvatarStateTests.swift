import XCTest
@testable import AvatarKit

final class AvatarStateTests: XCTestCase {
    func testBuildsFromAKindsName() {
        XCTAssertEqual(AvatarState(kind: "idle"), .idle)
        XCTAssertEqual(AvatarState(kind: "thinking"), .thinking)
        XCTAssertEqual(AvatarState(kind: "working", activeTasks: 2), .working(2))
        XCTAssertEqual(AvatarState(kind: "needs_you"), .needsYou)
        XCTAssertEqual(AvatarState(kind: "done"), .done)
        XCTAssertEqual(AvatarState(kind: "dancing"), .idle, "an unknown kind shows idle")
    }

    func testVoiceOverReadsTheState() {
        XCTAssertEqual(AvatarState.working(2).accessibilityDescription, "Marcel is working on 2 tasks")
        XCTAssertEqual(AvatarState.needsYou.accessibilityDescription, "Marcel needs you")
        XCTAssertEqual(AvatarState.thinking.accessibilityDescription(name: "Gigi"), "Gigi is thinking")
        XCTAssertEqual(AvatarState.reading.accessibilityDescription, "Marcel is reading")
        XCTAssertEqual(AvatarState.error.accessibilityDescription, "Marcel ran into a problem")
        XCTAssertEqual(AvatarState.talking.accessibilityDescription, "Marcel is writing")
    }
}
