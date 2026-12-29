import Foundation
import MarcelCore
import XCTest

@testable import MarcelChat

/// What the feed shows besides the messages: a day line above the first message of each day, and the failure line
/// of a message Marcel did not answer.
final class FeedTests: XCTestCase {
    private var calendar: Calendar!
    private var now: Date!

    override func setUp() {
        calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "Europe/Brussels")!
        calendar.locale = Locale(identifier: "en_GB")
        // Sunday 13 December 2026, 20:00 in Brussels.
        now = calendar.date(from: DateComponents(year: 2026, month: 12, day: 13, hour: 20))
    }

    private func at(_ day: Int, _ hour: Int, month: Int = 12, year: Int = 2026) -> Date {
        calendar.date(from: DateComponents(year: year, month: month, day: day, hour: hour))!
    }

    private func message(_ id: String, _ time: Date?) -> ChatMessage {
        ChatMessage(id: id, author: .member, text: id, time: time)
    }

    // MARK: Day lines

    func testADayIsTodayYesterdayOrItsDate() {
        XCTAssertEqual(DayLine.text(for: at(13, 1), now: now, calendar: calendar), "Today")
        XCTAssertEqual(DayLine.text(for: at(12, 23), now: now, calendar: calendar), "Yesterday")
        XCTAssertEqual(DayLine.text(for: at(9, 10), now: now, calendar: calendar), "Wednesday 9 December")
        XCTAssertEqual(DayLine.text(for: at(30, 10, month: 12, year: 2025), now: now, calendar: calendar),
                       "Tuesday, 30 December 2025", "another year says which (in the phone's own date format)")
    }

    /// The day on a side chat's line (MAR-346): short, so name and day fit on one line.
    func testAShortDayIsTodayYesterdayOrItsDayAndMonth() {
        XCTAssertEqual(DayLine.short(for: at(13, 1), now: now, calendar: calendar), "Today")
        XCTAssertEqual(DayLine.short(for: at(12, 23), now: now, calendar: calendar), "Yesterday")
        XCTAssertEqual(DayLine.short(for: at(9, 10), now: now, calendar: calendar), "9 Dec")
        XCTAssertEqual(DayLine.short(for: at(30, 10, month: 12, year: 2025), now: now, calendar: calendar), "30 Dec 2025")
    }

    func testADayLineGoesAboveTheFirstMessageOfEachDay() {
        let messages = [
            message("a", at(9, 10)), message("b", at(9, 11)),
            message("c", at(12, 23)),
            message("d", at(13, 0)), message("e", at(13, 8)),
        ]

        let items = Feed.items(messages, now: now, calendar: calendar)

        XCTAssertEqual(items.map(\.label), [
            "Wednesday 9 December", "a", "b", "Yesterday", "c", "Today", "d", "e",
        ])
    }

    func testAMessageWithoutATimeGetsNoDayLineAndDoesNotStartADay() {
        let items = Feed.items([message("a", nil), message("b", at(13, 9)), message("c", nil),
                                message("d", at(13, 10))], now: now, calendar: calendar)
        XCTAssertEqual(items.map(\.label), ["a", "Today", "b", "c", "d"])
    }

    func testDayLinesHaveIdsThatStayTheSameFromOneLoadToTheNext() {
        let first = Feed.items([message("a", at(13, 9))], now: now, calendar: calendar)
        let again = Feed.items([message("a", at(13, 9))], now: now, calendar: calendar)
        XCTAssertEqual(first.map(\.id), again.map(\.id))
        XCTAssertNotEqual(first[0].id, first[1].id)
    }

    // MARK: The failure line

    func testAFailedMessageSaysItIsKeptAndTheBackendsSentenceWaitsBehindWhatHappened() {
        let kept = UnsentMessage(text: "Hi", reason: "Something went wrong on Marcel's side.", code: "failed")
        let line = FailureLine(kept)
        XCTAssertEqual(line.sentence, "That didn't work. Your message is kept on this phone, so you can try again.")
        XCTAssertEqual(line.whatHappened, "Something went wrong on Marcel's side.")
        XCTAssertTrue(line.offersTryAgain)
    }

    func testAtTheDailyLimitTheBackendsSentenceIsShownAtOnceWithoutTryAgain() {
        let kept = UnsentMessage(text: "Hi", reason: "You have reached today's spending limit. A parent can raise it.",
                                 code: "daily_limit")
        let line = FailureLine(kept)
        XCTAssertEqual(line.sentence, "You have reached today's spending limit. A parent can raise it.")
        XCTAssertNil(line.whatHappened)
        XCTAssertFalse(line.offersTryAgain)
    }

    // MARK: When to scroll to the newest message (MAR-67)

    private let asked = ChatMessage(id: "phone-1", author: .member, text: "Hi", time: Date(timeIntervalSince1970: 1))

    func testALoadThatOnlyGivesOtherIdsAndTimesIsNothingNew() {
        let started = Date(timeIntervalSince1970: 2)
        let streamed = [asked, ChatMessage(id: "phone-2", author: .marcel, text: "Hello", time: started,
                                           work: Work(steps: ["weather"], started: started, finished: started))]
        let loaded = [ChatMessage(id: "01.0", author: .member, text: "Hi"),
                      ChatMessage(id: "02.0", author: .marcel, text: "Hello", work: Work(steps: ["weather"]))]
        XCTAssertEqual(Feed.Newest(streamed), Feed.Newest(loaded))
    }

    func testEverythingTheMemberCanSeeGrowIsNew() {
        let reply = ChatMessage(id: "r", author: .marcel, text: "Hello", isArriving: true)
        var longer = reply, withATool = reply, withAJob = reply, over = reply
        longer.text = "Hello there"
        withATool.work = Work(steps: ["weather"])
        withAJob.jobLines = ["Added"]
        over.isArriving = false
        for changed in [longer, withATool, withAJob, over] {
            XCTAssertNotEqual(Feed.Newest([asked, reply]), Feed.Newest([asked, changed]))
        }
    }

    func testTheSameNoteAnotherTimeIsNew() {
        let note = ChatMessage(id: "01.0", author: .marcel, text: "The bins go out tonight.")
        let again = ChatMessage(id: "02.0", author: .marcel, text: note.text)
        XCTAssertNotEqual(Feed.Newest([asked, note]), Feed.Newest([asked, note, again]))
        XCTAssertNotEqual(Feed.Newest([note, note, note]), Feed.Newest([note, note, note, again]))
    }
}
