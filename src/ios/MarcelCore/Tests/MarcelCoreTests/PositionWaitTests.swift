import Foundation
import XCTest

@testable import MarcelCore

/// MAR-125: the member may take time to answer iOS's "Allow Marcel to use your location?". The times are fake: each
/// test says at which second iOS reports what, and no test waits.
final class PositionWaitTests: XCTestCase {
    private let start = ContinuousClock.now

    private func at(_ seconds: Int) -> ContinuousClock.Instant {
        start.advanced(by: .seconds(seconds))
    }

    private func fresh() -> PositionWait<String> {
        PositionWait<String>(now: start)
    }

    func testAllowingAfterThirteenSecondsGivesThePlace() {
        let wait = fresh()
        wait.report(.questionOpen(true), now: at(0))
        XCTAssertNil(wait.outcome(now: at(13)))

        wait.report(.fix("Gent"), now: at(13))

        guard case let .fix(place)? = wait.outcome(now: at(13)) else { return XCTFail("no place") }
        XCTAssertEqual(place, "Gent")
    }

    func testAllowingAfterOneHundredAndTenSecondsGivesThePlace() {
        let wait = fresh()
        wait.report(.questionOpen(true), now: at(0))
        wait.report(.questionOpen(false), now: at(110))

        wait.report(.fix("Gent"), now: at(110))

        guard case let .fix(place)? = wait.outcome(now: at(110)) else { return XCTFail("no place") }
        XCTAssertEqual(place, "Gent")
    }

    func testAQuestionNobodyAnswersEndsAfterTwoMinutesWithNothing() {
        let wait = fresh()
        wait.report(.questionOpen(true), now: at(0))

        XCTAssertNil(wait.outcome(now: at(119)))
        guard case .nothing? = wait.outcome(now: at(120)) else { return XCTFail("still waiting at two minutes") }
    }

    func testWithoutAQuestionTheLimitIsTenSeconds() {
        let wait = fresh()

        XCTAssertNil(wait.outcome(now: at(9)))
        guard case .nothing? = wait.outcome(now: at(10)) else { return XCTFail("still waiting at ten seconds") }
    }

    func testAPlaceAfterTheDeadlineIsNotGiven() {
        let wait = fresh()
        wait.report(.fix("Gent"), now: at(11))

        guard case .nothing? = wait.outcome(now: at(11)) else { return XCTFail("a late place was given") }
    }

    func testTheAnswerAfterTheQuestionIsClosedHasTenSecondsMore() {
        let wait = fresh()
        wait.report(.questionOpen(true), now: at(0))
        wait.report(.questionOpen(false), now: at(110))

        XCTAssertNil(wait.outcome(now: at(119)))
        guard case .nothing? = wait.outcome(now: at(120)) else { return XCTFail("waited past ten seconds after the question") }
    }

    func testARefusalIsGivenAtOnce() {
        let wait = fresh()
        wait.report(.questionOpen(true), now: at(0))

        wait.report(.refused, now: at(5))

        guard case .refused? = wait.outcome(now: at(5)) else { return XCTFail("a refusal was not given") }
    }

    func testTheWaitNeverRunsPastTheHardLimit() {
        let wait = fresh()
        wait.report(.questionOpen(true), now: at(0))
        wait.report(.questionOpen(false), now: at(119))
        wait.report(.questionOpen(true), now: at(119))
        wait.report(.questionOpen(false), now: at(125))

        guard case .nothing? = wait.outcome(now: at(130)) else { return XCTFail("waited past 130 seconds") }
    }

    func testAWaitThatIsStoppedEndsWithNothing() {
        let wait = fresh()
        wait.finish()

        guard case .nothing? = wait.outcome(now: at(1)) else { return XCTFail("a stopped wait is still waiting") }
    }
}
