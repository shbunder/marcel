import Foundation

/// What Marcel asked the phone's calendar (PHONE-1): which days, and which words to look for.
public struct CalendarQuestion: Equatable, Sendable {
    /// The most days one question may cover: a month.
    static let mostDays = 31

    /// The start of the first day asked for, where the phone is.
    public let firstDay: Date
    /// The start of the day after the last one asked for.
    public let afterLastDay: Date
    public let words: String?

    /// Reads `arguments`, the tool's JSON; nil when they are not what the tool declares. Left out, the days are
    /// today only.
    public init?(arguments: String, today: Date, calendar: Calendar) {
        let given: [String: Any]
        if arguments.trimmingCharacters(in: .whitespaces).isEmpty {
            given = [:]
        } else {
            guard let read = try? JSONSerialization.jsonObject(with: Data(arguments.utf8)) as? [String: Any]
            else { return nil }
            given = read
        }
        var first = calendar.startOfDay(for: today)
        if let day = given["first_day"] {
            guard let text = day as? String, let date = Self.day(text, calendar) else { return nil }
            first = date
        }
        let days = min(max((given["days"] as? Int) ?? 1, 1), Self.mostDays)
        guard let after = calendar.date(byAdding: .day, value: days, to: first) else { return nil }
        firstDay = first
        afterLastDay = after
        words = (given["words"] as? String).flatMap { $0.isEmpty ? nil : $0 }
    }

    private static func day(_ text: String, _ calendar: Calendar) -> Date? {
        let reader = DateFormatter()
        reader.locale = Locale(identifier: "en_US_POSIX")
        reader.calendar = calendar
        reader.timeZone = calendar.timeZone
        reader.dateFormat = "yyyy-MM-dd"
        return reader.date(from: text)
    }

    /// True when the words are left out, or `texts` contain them, whatever their case.
    func matches(_ texts: String?...) -> Bool {
        guard let words else { return true }
        return texts.contains { $0?.localizedCaseInsensitiveContains(words) ?? false }
    }
}

/// One event from the phone's calendar. `notes` are searched, never sent: they often hold codes and the like.
public struct CalendarEvent: Equatable, Sendable {
    public var title: String
    public var start: Date
    public var end: Date
    public var allDay: Bool
    public var calendar: String
    public var place: String?
    public var notes: String?

    public init(title: String, start: Date, end: Date, allDay: Bool, calendar: String, place: String?,
                notes: String?) {
        self.title = title
        self.start = start
        self.end = end
        self.allDay = allDay
        self.calendar = calendar
        self.place = place
        self.notes = notes
    }
}

/// One reminder not yet done. `notes` are searched, never sent.
public struct CalendarReminder: Equatable, Sendable {
    public var title: String
    public var due: Date?
    /// False for a reminder due on a day, not at an hour.
    public var dueHasTime: Bool
    public var list: String
    public var notes: String?

    public init(title: String, due: Date?, dueHasTime: Bool, list: String, notes: String?) {
        self.title = title
        self.due = due
        self.dueHasTime = dueHasTime
        self.list = list
        self.notes = notes
    }
}

/// The phone's answer to a calendar question: the events and reminders that match it, in order.
public struct CalendarPage: Equatable, Sendable {
    public let question: CalendarQuestion
    public let events: [CalendarEvent]
    public let reminders: [CalendarReminder]
    public let timeZone: TimeZone

    /// Keeps what contains the question's words, and puts events by start and reminders by due date, those without
    /// one last.
    public init(_ question: CalendarQuestion, events: [CalendarEvent], reminders: [CalendarReminder],
                timeZone: TimeZone) {
        self.question = question
        self.events = events.filter { question.matches($0.title, $0.place, $0.notes) }.sorted { $0.start < $1.start }
        self.reminders = reminders.filter { question.matches($0.title, $0.notes) }
            .sorted { ($0.due ?? .distantFuture) < ($1.due ?? .distantFuture) }
        self.timeZone = timeZone
    }

    var json: [String: Any] {
        let lastDay = question.afterLastDay.addingTimeInterval(-1)
        return [
            "first_day": write(question.firstDay, time: false),
            "last_day": write(lastDay, time: false),
            "time_zone": timeZone.identifier,
            "events": events.map { event in
                var row: [String: Any] = ["title": event.title, "calendar": event.calendar,
                                          "start": write(event.start, time: !event.allDay),
                                          "end": write(event.end, time: !event.allDay)]
                if event.allDay { row["all_day"] = true }
                if let place = event.place, !place.isEmpty { row["place"] = place }
                return row
            },
            "reminders": reminders.map { reminder in
                var row: [String: Any] = ["title": reminder.title, "list": reminder.list]
                if let due = reminder.due { row["due"] = write(due, time: reminder.dueHasTime) }
                return row
            },
        ]
    }

    /// A date as the model reads it, in the phone's time zone: `2026-12-15 14:00`, or `2026-12-15` for a whole day.
    private func write(_ date: Date, time: Bool) -> String {
        let writer = DateFormatter()
        writer.locale = Locale(identifier: "en_US_POSIX")
        writer.timeZone = timeZone
        writer.dateFormat = time ? "yyyy-MM-dd HH:mm" : "yyyy-MM-dd"
        return writer.string(from: date)
    }
}
