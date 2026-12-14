import Foundation
import XCTest

@testable import MarcelCore

/// PHONE-1: Marcel asks the phone for the member's calendar and reminders. The question is recorded from a real
/// marcel-agent (Fixtures/calendar-question.sse); the phone's calendar here is made up.
final class PhoneCalendarTests: XCTestCase {
    private let brussels = TimeZone(identifier: "Europe/Brussels")!
    private var calendar: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = brussels
        return calendar
    }

    private func at(_ day: Int, _ hour: Int, _ minute: Int = 0) -> Date {
        calendar.date(from: DateComponents(year: 2026, month: 12, day: day, hour: hour, minute: minute))!
    }

    private func question(_ arguments: String, today: Int = 14) -> CalendarQuestion? {
        CalendarQuestion(arguments: arguments, today: at(today, 10), calendar: calendar)
    }

    // MARK: The question, as Marcel asks it

    func testTheQuestionComesWithWhatMarcelAskedFor() throws {
        let reply = Reply.reading(try ReplyTests.lines("calendar-question.sse"))

        XCTAssertEqual(reply.questionsForThePhone, [
            Reply.Step(id: "pyd_ai_tool_call_id__phone_calendar", name: "phone_calendar", done: false,
                       arguments: #"{"first_day": "2026-12-15", "days": 2, "words": "dentist"}"#),
        ])
    }

    func testTheDaysAndWordsAreReadFromTheQuestion() throws {
        let asked = try XCTUnwrap(question(#"{"first_day": "2026-12-15", "days": 2, "words": "dentist"}"#))

        XCTAssertEqual(asked.firstDay, at(15, 0))
        XCTAssertEqual(asked.afterLastDay, at(17, 0))
        XCTAssertEqual(asked.words, "dentist")
    }

    func testLeftOutTheQuestionIsForTodayWithNoWords() throws {
        for arguments in ["", "{}"] {
            let asked = try XCTUnwrap(question(arguments))

            XCTAssertEqual(asked.firstDay, at(14, 0), arguments)
            XCTAssertEqual(asked.afterLastDay, at(15, 0), arguments)
            XCTAssertNil(asked.words, arguments)
        }
    }

    func testMoreThanAMonthIsAMonth() throws {
        let aMonthOn = calendar.date(from: DateComponents(year: 2027, month: 1, day: 14))
        XCTAssertEqual(try XCTUnwrap(question(#"{"days": 400}"#)).afterLastDay, aMonthOn)
        XCTAssertEqual(try XCTUnwrap(question(#"{"days": 31}"#)).afterLastDay, aMonthOn)
        XCTAssertEqual(try XCTUnwrap(question(#"{"days": 0}"#)).afterLastDay, at(15, 0))
    }

    func testADayThatIsNotADateIsAWrongQuestion() {
        XCTAssertNil(question(#"{"first_day": "next tuesday"}"#))
        XCTAssertNil(question("not json"))
    }

    // MARK: The answer, as marcel-agent's model reads it

    private let dentist = CalendarEvent(title: "Dentist", start: Date(), end: Date(), allDay: false,
                                        calendar: "Family", place: "Veldstraat 1, Gent", notes: nil)

    func testEventsAndRemindersAreGivenInOrderWithTheirTimesWhereThePhoneIs() throws {
        let asked = try XCTUnwrap(question(#"{"first_day": "2026-12-15", "days": 2}"#))
        var late = dentist
        late.title = "Dinner"
        late.start = at(16, 19)
        late.end = at(16, 21, 30)
        late.place = nil
        var early = dentist
        early.start = at(15, 14)
        early.end = at(15, 14, 30)
        var holiday = dentist
        holiday.title = "School holiday"
        holiday.allDay = true
        holiday.start = at(15, 0)
        holiday.end = at(16, 23, 59)
        holiday.place = ""
        let reminders = [
            CalendarReminder(title: "Call the plumber", due: at(15, 9), dueHasTime: true, list: "Home", notes: nil),
            CalendarReminder(title: "Buy stamps", due: nil, dueHasTime: false, list: "Errands", notes: nil),
            CalendarReminder(title: "Pay the rent", due: at(16, 0), dueHasTime: false, list: "Home", notes: nil),
        ]

        let answer = PhoneAnswer.calendar(CalendarPage(asked, events: [late, early, holiday], reminders: reminders,
                                                       timeZone: brussels))

        XCTAssertEqual(answer.json, #"{"events":["#
            + #"{"all_day":true,"calendar":"Family","end":"2026-12-16","start":"2026-12-15","title":"School holiday"},"#
            + #"{"calendar":"Family","end":"2026-12-15 14:30","place":"Veldstraat 1, Gent","start":"2026-12-15 14:00","#
            + #""title":"Dentist"},"#
            + #"{"calendar":"Family","end":"2026-12-16 21:30","start":"2026-12-16 19:00","title":"Dinner"}],"#
            + #""first_day":"2026-12-15","last_day":"2026-12-16","reminders":["#
            + #"{"due":"2026-12-15 09:00","list":"Home","title":"Call the plumber"},"#
            + #"{"due":"2026-12-16","list":"Home","title":"Pay the rent"},"#
            + #"{"list":"Errands","title":"Buy stamps"}],"time_zone":"Europe/Brussels"}"#)
    }

    func testWordsKeepOnlyWhatContainsThemInTitlePlaceOrNotes() throws {
        let asked = try XCTUnwrap(question(#"{"words": "GENT"}"#))
        var other = dentist
        other.title = "Gym"
        other.place = "Leuven"
        var noted = dentist
        noted.title = "Lunch"
        noted.place = nil
        noted.notes = "with Anna in Gent"
        let reminders = [
            CalendarReminder(title: "Gent tickets", due: nil, dueHasTime: false, list: "Home", notes: nil),
            CalendarReminder(title: "Milk", due: nil, dueHasTime: false, list: "Home", notes: "not in town"),
            CalendarReminder(title: "Parking", due: nil, dueHasTime: false, list: "Home", notes: "near Gent station"),
        ]

        let page = CalendarPage(asked, events: [dentist, other, noted], reminders: reminders, timeZone: brussels)

        XCTAssertEqual(page.events.map(\.title), ["Dentist", "Lunch"])
        XCTAssertEqual(page.reminders.map(\.title), ["Gent tickets", "Parking"])
    }

    func testANotesFieldIsNeverSentOnlySearched() throws {
        var noted = dentist
        noted.notes = "door code 4711"
        let asked = try XCTUnwrap(question("{}"))

        let json = PhoneAnswer.calendar(CalendarPage(asked, events: [noted], reminders: [], timeZone: brussels)).json

        XCTAssertFalse(json.contains("4711"))
    }

    func testWithoutPermissionTheAnswerSaysSo() {
        XCTAssertEqual(PhoneAnswer.notAllowed(to: "their calendar and reminders").json,
                       #"{"error":"The member has not allowed Marcel to see their calendar and reminders."}"#)
    }

    func testAWrongQuestionIsAnsweredWithWhatIsWrong() {
        XCTAssertEqual(PhoneAnswer.wrongQuestion("first_day is a date, as 2026-12-15.").json,
                       #"{"error":"first_day is a date, as 2026-12-15."}"#)
    }

    func testThePhoneAnswersItsCalendar() {
        XCTAssertTrue(PhoneAnswer.tools.contains("phone_calendar"))
    }
}
