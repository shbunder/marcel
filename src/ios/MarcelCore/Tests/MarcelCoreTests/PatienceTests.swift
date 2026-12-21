import Foundation
import XCTest

@testable import MarcelCore

/// MAR-119: iOS can leave the app waiting for good, and does not always stop when it is told to. The wait ends anyway.
final class PatienceTests: XCTestCase {
    private let question = Reply.Step(id: "q", name: "phone_location", done: false)

    func testAnAnswerInTimeIsGivenAtOnce() async {
        let started = ContinuousClock.now

        let answer = await waiting(atMost: .seconds(60), otherwise: "too late") { "Gent" }

        XCTAssertEqual(answer, "Gent")
        XCTAssertLessThan(ContinuousClock.now - started, .seconds(30))
    }

    func testAPhoneThatNeverAnswersAndDoesNotStopIsNotWaitedFor() async {
        let started = ContinuousClock.now
        let wait = ask(SlowPhone(), atMost: .milliseconds(300))

        await fulfillment(of: [wait.ended], timeout: 30)

        XCTAssertEqual(wait.answer, .notAllowed(to: "wait"))
        XCTAssertGreaterThanOrEqual(ContinuousClock.now - started, .milliseconds(300))
    }

    func testWhatIsTooLateIsToldToStop() async {
        let stopped = expectation(description: "told to stop")

        let answer = await waiting(atMost: .milliseconds(100), otherwise: "too late") {
            try? await Task.sleep(for: .seconds(600))
            if Task.isCancelled { stopped.fulfill() }
            return "Gent"
        }

        XCTAssertEqual(answer, "too late")
        await fulfillment(of: [stopped], timeout: 30)
    }

    func testNobodyListeningAnyMoreEndsTheWait() async {
        let phone = SlowPhone()
        let wait = ask(phone, atMost: .seconds(600))
        await phone.isAsked()

        wait.task?.cancel()

        await fulfillment(of: [wait.ended], timeout: 30)
        XCTAssertEqual(wait.answer, .notAllowed(to: "wait"))
    }

    /// A wait beside the test, so that one that never ends fails the test and does not hold it up.
    private final class Wait: @unchecked Sendable {
        let ended = XCTestExpectation(description: "the wait ended")
        var answer: PhoneAnswer?
        var task: Task<Void, Never>?
    }

    private func ask(_ phone: SlowPhone, atMost limit: Duration) -> Wait {
        let wait = Wait()
        let question = question
        wait.task = Task {
            wait.answer = await waiting(atMost: limit, otherwise: .notAllowed(to: "wait")) {
                await phone.answer(question)
            }
            wait.ended.fulfill()
        }
        return wait
    }
}
