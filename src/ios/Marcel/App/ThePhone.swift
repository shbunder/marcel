import MarcelCore

/// Answers each of Marcel's questions for the phone with the part of iOS that knows (LOC-1, PHONE-1).
struct ThePhone: PhoneAnswering {
    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        switch question.name {
        case "phone_location": await PhoneLocator().answer(question)
        case "phone_calendar": await PhoneCalendar().answer(question)
        default: .unknown
        }
    }
}
