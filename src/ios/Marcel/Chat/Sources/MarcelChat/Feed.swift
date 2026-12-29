import Foundation
import MarcelCore

/// One row of the feed: a message, or the day line above the first message of a day.
enum FeedItem: Identifiable, Equatable {
    case day(String, id: String)
    case message(ChatMessage)

    var id: String {
        switch self {
        case .day(_, let id): id
        case .message(let message): message.id
        }
    }

    /// What the row says, for tests.
    var label: String {
        switch self {
        case .day(let text, _): text
        case .message(let message): message.text
        }
    }
}

enum Feed {
    /// What the newest messages say. Another id or time is nothing new: a load gives both to a reply that streamed in.
    struct Newest: Equatable {
        private struct Said: Equatable {
            let author: ChatMessage.Author
            let text: String
            let isArriving: Bool
            let steps: [String]
            let jobLines: [String]
        }

        private let said: [Said]

        /// More than the last one: a job can leave the same note time after time.
        init(_ messages: [ChatMessage]) {
            said = messages.suffix(20).map {
                Said(author: $0.author, text: $0.text, isArriving: $0.isArriving, steps: $0.work?.steps ?? [],
                     jobLines: $0.jobLines)
            }
        }
    }

    /// The messages with a day line above the first message of each day. A message without a time gets none and
    /// does not start a day.
    static func items(_ messages: [ChatMessage], now: Date = .now, calendar: Calendar = .current) -> [FeedItem] {
        var items: [FeedItem] = []
        var day: Date?
        for message in messages {
            if let time = message.time {
                let start = calendar.startOfDay(for: time)
                if start != day {
                    // Named after the message below it, so it keeps its id from one load to the next.
                    items.append(.day(DayLine.text(for: time, now: now, calendar: calendar), id: "day." + message.id))
                    day = start
                }
            }
            items.append(.message(message))
        }
        return items
    }
}

/// "Today", "Yesterday", or the date: "Wednesday 9 December", with the year when it is another year.
enum DayLine {
    static func text(for date: Date, now: Date, calendar: Calendar) -> String {
        if calendar.isDate(date, inSameDayAs: now) { return String(localized: "Today", bundle: .module) }
        if let yesterday = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(date, inSameDayAs: yesterday) {
            return String(localized: "Yesterday", bundle: .module)
        }
        let sameYear = calendar.component(.year, from: date) == calendar.component(.year, from: now)
        var style = Date.FormatStyle(date: .omitted, time: .omitted, locale: calendar.locale ?? .current,
                                     calendar: calendar, timeZone: calendar.timeZone)
            .weekday(.wide).day().month(.wide)
        if !sameYear { style = style.year() }
        return date.formatted(style)
    }

    /// The same, short, for one line of a list: "Today", "Yesterday", or "9 Dec", with the year when it is another year.
    static func short(for date: Date, now: Date, calendar: Calendar) -> String {
        if calendar.isDate(date, inSameDayAs: now) { return String(localized: "Today", bundle: .module) }
        if let yesterday = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(date, inSameDayAs: yesterday) {
            return String(localized: "Yesterday", bundle: .module)
        }
        let sameYear = calendar.component(.year, from: date) == calendar.component(.year, from: now)
        var style = Date.FormatStyle(date: .omitted, time: .omitted, locale: calendar.locale ?? .current,
                                     calendar: calendar, timeZone: calendar.timeZone)
            .day().month(.abbreviated)
        if !sameYear { style = style.year() }
        return date.formatted(style)
    }
}

/// What is said, on Marcel's side, under a message Marcel did not answer.
struct FailureLine: Equatable {
    static var kept: String {
        String(localized: "That didn't work. Your message is kept on this phone, so you can try again.", bundle: .module)
    }

    /// Always shown.
    let sentence: String
    /// Behind "What happened": the backend's own sentence, or the app's when the connection failed.
    let whatHappened: String?
    let offersTryAgain: Bool

    init(_ message: UnsentMessage) {
        offersTryAgain = message.canTryAgain
        // At the daily limit the backend's sentence is the useful one, and trying again cannot help.
        sentence = message.canTryAgain ? Self.kept : message.reason
        whatHappened = message.canTryAgain ? message.reason : nil
    }
}
