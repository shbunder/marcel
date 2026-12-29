import EventKit
import MarcelCore

/// Reads the member's calendar and reminders with iOS when Marcel asks (PHONE-1): every account on the phone at once.
/// Nothing is kept on the phone. The first time, iOS asks the member's permission for each, with the sentences in the
/// app's settings (`NSCalendarsFullAccessUsageDescription`, `NSRemindersFullAccessUsageDescription`).
struct PhoneCalendar: PhoneAnswering {
    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        let calendar = Calendar.current
        guard let asked = CalendarQuestion(arguments: question.arguments, today: .now, calendar: calendar) else {
            // not shown: words for the model
            return .wrongQuestion("first_day is a date, as 2026-12-15, and days a whole number from 1 to 31.")
        }
        let store = EKEventStore()
        let mayEvents = (try? await store.requestFullAccessToEvents()) ?? false
        let mayReminders = (try? await store.requestFullAccessToReminders()) ?? false
        // not shown: words for the model
        guard mayEvents || mayReminders else { return .notAllowed(to: "their calendar and reminders") }
        let events = mayEvents ? Self.events(asked, in: store) : []
        let reminders = mayReminders ? await Self.reminders(asked, in: store, calendar: calendar) : []
        return .calendar(CalendarPage(asked, events: events, reminders: reminders, timeZone: calendar.timeZone))
    }

    private static func events(_ asked: CalendarQuestion, in store: EKEventStore) -> [CalendarEvent] {
        let within = store.predicateForEvents(withStart: asked.firstDay, end: asked.afterLastDay, calendars: nil)
        return store.events(matching: within).map {
            CalendarEvent(title: $0.title ?? "", start: $0.startDate, end: $0.endDate, allDay: $0.isAllDay,
                          calendar: $0.calendar?.title ?? "", place: $0.location, notes: $0.notes)
        }
    }

    /// Not done, and due before the day after the last one asked, or with no date at all.
    private static func reminders(_ asked: CalendarQuestion, in store: EKEventStore,
                                  calendar: Calendar) async -> [CalendarReminder] {
        let open = store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: nil)
        let found: [CalendarReminder] = await withCheckedContinuation { done in
            store.fetchReminders(matching: open) { reminders in
                done.resume(returning: (reminders ?? []).map { reminder in
                    let due = reminder.dueDateComponents
                    return CalendarReminder(title: reminder.title ?? "", due: due.flatMap { calendar.date(from: $0) },
                                            dueHasTime: due?.hour != nil, list: reminder.calendar?.title ?? "",
                                            notes: reminder.notes)
                })
            }
        }
        return found.filter { ($0.due ?? .distantPast) < asked.afterLastDay }
    }
}
