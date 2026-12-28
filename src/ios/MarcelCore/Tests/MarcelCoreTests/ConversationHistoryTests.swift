import Foundation
import XCTest

@testable import MarcelCore

/// The conversation so far, from `GET /conversation`, as the screen shows it: one row per message of the member,
/// one row per reply of Marcel however many messages the backend stored for it, with its tool steps and times.
final class ConversationHistoryTests: XCTestCase {
    private func recorded() throws -> [ChatMessage] {
        let data = try Data(contentsOf: ReplyTests.fixtures.appending(path: "conversation.json"))
        return try ConversationHistory.messages(from: data)
    }

    private func time(_ text: String) -> Date {
        try! Date(text, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
    }

    func testARecordedConversationBecomesOneRowPerMessageAndPerReply() throws {
        let rows = try recorded()

        XCTAssertEqual(rows.map(\.author), [.member, .marcel, .member, .marcel, .member, .marcel, .member, .marcel])
        XCTAssertEqual(rows.map(\.text), [
            "Hello Marcel", "One, two, three, four, five, done.",
            "Use a tool for the weather", "It is sunny in Ghent, 12 degrees.",
            "Send a mail to the plumber", "",
            "Count slowly", "One, two, three, four, five, done.",
        ])
        XCTAssertTrue(rows.allSatisfy { !$0.isArriving })
    }

    func testTheMembersMessagesKeepTheIdsTheAppGaveThem() throws {
        let rows = try recorded()
        XCTAssertEqual(rows.filter { $0.author == .member }.map(\.id), ["msg-1", "msg-2", "msg-3", "msg-5"])
    }

    func testAReplyWithAToolStepCarriesItsStepsAndHowLongItTook() throws {
        let rows = try recorded()
        let weather = rows[3]

        XCTAssertEqual(weather.work?.steps, ["weather"])
        // From the member's message to Marcel's last message of the reply.
        XCTAssertEqual(weather.work?.started, rows[2].time)
        XCTAssertNotNil(weather.work?.finished)
        XCTAssertGreaterThan(weather.work!.finished!, weather.work!.started!)
        XCTAssertNil(rows[1].work, "no tool, no work line")
        XCTAssertNil(rows[0].work)
    }

    func testAQuestionInTheConversationIsItsCardWithWhatWasAnswered() throws {
        let rows = try recorded()
        XCTAssertEqual(rows[5].work?.steps, ["send_mail"])
        XCTAssertEqual(rows[5].approvals, [Approval(
            id: "int-call_mail_1", sentence: [.words("Use "), .value("send_mail"), .words(" now?")],
            details: [.init(name: "to", value: "the plumber")], answer: .no)])
    }

    /// MAR-10: an open question comes with the conversation, so it is still there after a restart and on another phone.
    /// What Marcel said after a question it asked stands under the card, as a reply of its own.
    func testAnOpenQuestionIsAnOpenCardAndWhatFollowsAnAnsweredOneIsAReplyOfItsOwn() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Mail Ann, and then Ben"},
            {"id": "b", "role": "assistant", "content": "Here it is.", "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "mail_send", "arguments": "{}"}}]},
            {"id": "c", "role": "tool", "toolCallId": "t1", "content": "sent"},
            {"id": "d", "role": "assistant", "content": "Sent. And this one?", "toolCalls": [
                {"id": "t2", "type": "function", "function": {"name": "mail_send", "arguments": "{}"}}]}
        ], "times": {}, "questions": [
            {"id": "int-t1", "says": [{"words": "Send it?"}], "button": "Send", "details": [], "answer": "yes"},
            {"id": "int-t2", "says": [{"words": "Send it?"}], "button": "Send", "details": [], "answer": null},
            {"id": "int-unreadable", "says": []}
        ]}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["Mail Ann, and then Ben", "Here it is.", "Sent. And this one?"])
        XCTAssertEqual(rows[1].approvals.map(\.answer), [.yes])
        XCTAssertEqual(rows[2].approvals.map(\.id), ["int-t2"])
        XCTAssertTrue(rows[2].approvals[0].isOpen)
        XCTAssertEqual(rows[2].approvals[0].button, "Send")
    }

    func testEveryRowHasItsTime() throws {
        let rows = try recorded()
        XCTAssertEqual(rows[0].time!.timeIntervalSince1970,
                       time("2026-12-13T18:43:15.261179+00:00").timeIntervalSince1970, accuracy: 0.001)
        XCTAssertTrue(rows.allSatisfy { $0.time != nil })
        // A reply's time is that of its first message.
        XCTAssertLessThanOrEqual(rows[0].time!, rows[1].time!)
    }

    func testTimesAreReadWithAndWithoutFractionsOfASecond() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Hi"},
            {"id": "b", "role": "assistant", "content": "Hello"}
        ], "times": {"a": "2026-12-13T09:00:00+00:00", "b": "2026-12-13T09:00:01.250000+00:00"}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows[0].time, Date(timeIntervalSince1970: 1_797_152_400))
        XCTAssertEqual(rows[1].time!.timeIntervalSince1970, 1_797_152_401.25, accuracy: 0.001)
    }

    func testTwoTextsInOneReplyAreTwoParagraphsAndAMessageWithoutATimeHasNone() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Hi"},
            {"id": "b", "role": "assistant", "content": "Let me look."},
            {"id": "c", "role": "assistant", "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "calendar", "arguments": "{}"}},
                {"id": "t2", "type": "function", "function": {"name": "mail", "arguments": "{}"}}]},
            {"id": "d", "role": "tool", "content": "ok", "toolCallId": "t1"},
            {"id": "e", "role": "tool", "content": "ok", "toolCallId": "t2"},
            {"id": "f", "role": "assistant", "content": "All clear."}
        ], "times": {}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.count, 2)
        XCTAssertEqual(rows[1].id, "b", "a reply is named after its first message")
        XCTAssertEqual(rows[1].text, "Let me look.\n\nAll clear.")
        XCTAssertEqual(rows[1].work, Work(steps: ["calendar", "mail"]))
        XCTAssertNil(rows[0].time)
    }

    func testMessagesTheScreenDoesNotShowAreLeftOut() throws {
        let json = """
        {"messages": [
            {"id": "s", "role": "system", "content": "secret"},
            {"id": "a", "role": "user", "content": [{"type": "audio", "source": {"type": "data", "value": ""}}]},
            {"id": "r", "role": "reasoning", "content": "hmm"},
            {"id": "b", "role": "assistant", "content": "Nice."}
        ], "times": {}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["", "Nice."], "a message without text keeps its place")
        XCTAssertEqual(rows.map(\.author), [.member, .marcel])
    }

    func testTheBackendSaysWhetherAReplyIsStillBeingWritten() throws {
        let running = #"{"messages": [{"id": "a", "role": "user", "content": "Hi"}], "times": {}, "running": true}"#
        XCTAssertEqual(try ConversationHistory.conversation(from: Data(running.utf8)).running, true)
        let idle = #"{"messages": [], "times": {}, "running": false}"#
        XCTAssertEqual(try ConversationHistory.conversation(from: Data(idle.utf8)).running, false)
        let older = #"{"messages": [], "times": {}}"#
        XCTAssertEqual(try ConversationHistory.conversation(from: Data(older.utf8)).running, false,
                       "a backend that does not say is taken as not running")
        XCTAssertEqual(try ConversationHistory.conversation(from: Data(running.utf8)).messages.map(\.text), ["Hi"])
    }

    func testWhatAJobDidShowsAsMarcelsOwnMessageAndOtherActivitiesAreLeftOut() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Remind me at 8"},
            {"id": "b", "role": "assistant", "content": "I will."},
            {"id": "c", "role": "activity", "activityType": "job_note",
             "content": {"instruction": "Remind me of the bins.", "text": "Put the bins out."}},
            {"id": "d", "role": "activity", "activityType": "something_new", "content": {"text": "not for the screen"}},
            {"id": "e", "role": "activity", "activityType": "job_note", "content": {"instruction": "Say hi."}}
        ], "times": {"c": "2026-12-14T07:00:01.5+00:00"}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["Remind me at 8", "I will.", "Put the bins out."])
        XCTAssertEqual(rows.map(\.author), [.member, .marcel, .marcel])
        XCTAssertEqual(rows[2].id, "c")
        XCTAssertEqual(rows[2].time, time("2026-12-14T07:00:01.5+00:00"))
        XCTAssertNil(rows[2].work)
    }

    func testAnAnswerSentFromASideChatShowsAsARowThatNamesItsSideChat() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Plan my week"},
            {"id": "b", "role": "assistant", "content": "Here is a plan."},
            {"id": "c", "role": "activity", "activityType": "side_chat_note",
             "content": {"side_chat_id": "side-1", "title": "Plan the week", "text": "Use the blue plan."}},
            {"id": "d", "role": "activity", "activityType": "side_chat_note",
             "content": {"side_chat_id": "side-2", "title": null, "text": "Untitled one."}}
        ], "times": {"c": "2026-12-21T09:00:00+00:00"}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["Plan my week", "Here is a plan.", "Use the blue plan.", "Untitled one."])
        XCTAssertEqual(rows[2].fromSideChat, SideChatReference(id: "side-1", title: "Plan the week"))
        XCTAssertEqual(rows[3].fromSideChat, SideChatReference(id: "side-2", title: nil))
        XCTAssertNil(rows[1].fromSideChat)
    }

    func testANoteAboutAFailingBackgroundTaskShowsAsAJobsNoteDoes() throws {
        let failing = "The background task bank_fetch of harry keeps failing. The last error: the bank did not answer"
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Good morning"},
            {"id": "b", "role": "assistant", "content": "Morning!"},
            {"id": "c", "role": "activity", "activityType": "task_note",
             "content": {"service": "harry", "task": "bank_fetch", "member": null, "working": false,
                         "text": "\(failing)"}},
            {"id": "d", "role": "assistant", "content": "Anything else?"},
            {"id": "e", "role": "activity", "activityType": "task_note",
             "content": {"service": "harry", "task": "bank_fetch", "member": "Ben", "working": true,
                         "text": "It works again."}},
            {"id": "f", "role": "assistant", "content": "One."},
            {"id": "g", "role": "activity", "activityType": "task_note", "content": {"service": "harry"}},
            {"id": "h", "role": "assistant", "content": "Two."}
        ], "times": {"c": "2026-12-18T07:00:01.5+00:00", "e": "2026-12-18T09:30:00+00:00"}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.id), ["a", "b", "c", "d", "e", "f"], "a row of its own, and none without a text")
        XCTAssertEqual(rows.map(\.text), ["Good morning", "Morning!", failing, "Anything else?", "It works again.",
                                          "One.\n\nTwo."])
        guard rows.count == 6 else { return }
        XCTAssertEqual(rows[2], ChatMessage(id: "c", author: .marcel, text: failing,
                                            time: time("2026-12-18T07:00:01.5+00:00")))
        XCTAssertEqual(rows[4].time, Date(timeIntervalSince1970: 1_797_586_200))
    }

    func testAJobLineShowsUnderTheReplyItBelongsTo() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Remind me of the bins"},
            {"id": "b", "role": "assistant", "content": "",
             "toolCalls": [{"id": "t1", "type": "function", "function": {"name": "schedule_job", "arguments": "{}"}}]},
            {"id": "c", "role": "tool", "toolCallId": "t1", "content": "Done."},
            {"id": "d", "role": "activity", "activityType": "job_change", "content": {"text": "Job added: every day."}},
            {"id": "d2", "role": "activity", "activityType": "job_change", "content": {"text": "Job cancelled: B."}},
            {"id": "e", "role": "assistant", "content": "I will."},
            {"id": "f", "role": "user", "content": "Thanks"}
        ], "times": {}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["Remind me of the bins", "I will.", "Thanks"])
        XCTAssertEqual(rows.map(\.jobLines), [[], ["Job added: every day.", "Job cancelled: B."], []])
    }

    func testAConnectionOfferedStaysACardOfItsReply() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Read my mail"},
            {"id": "b", "role": "assistant", "content": "",
             "toolCalls": [{"id": "t1", "type": "function", "function": {"name": "offer_connection", "arguments": "{}"}}]},
            {"id": "c", "role": "tool", "toolCallId": "t1", "content": "A card is shown."},
            {"id": "d", "role": "activity", "activityType": "connection_offer",
             "content": {"connection": "mail", "name": "Mail", "text": "Offered to connect Mail."}},
            {"id": "d2", "role": "activity", "activityType": "connection_offer", "content": {"text": "Not a card."}},
            {"id": "e", "role": "assistant", "content": "Connect Mail on the card."},
            {"id": "f", "role": "user", "content": "Done"}
        ], "times": {}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["Read my mail", "Connect Mail on the card.", "Done"])
        XCTAssertEqual(rows.map(\.offers), [[], [ConnectionOffer(connection: "mail", name: "Mail")], []])
        XCTAssertEqual(rows.map(\.jobLines), [[], [], []])
    }

    func testAMessageKeptBeforeOffersHasNone() throws {
        let kept = #"{"id":"a","author":"marcel","text":"Hi","isArriving":false,"jobLines":[]}"#
        let message = try JSONDecoder().decode(ChatMessage.self, from: Data(kept.utf8))

        XCTAssertEqual(message.offers, [])
    }

    func testAnOfferIsKeptOnThePhone() throws {
        let message = ChatMessage(id: "a", author: .marcel, text: "", offers: [ConnectionOffer(connection: "mail", name: "Mail")])
        let again = try JSONDecoder().decode(ChatMessage.self, from: JSONEncoder().encode(message))

        XCTAssertEqual(again, message)
    }

    // MARK: A message that waits for the phone's answer (MAR-113)

    private func waiting(_ after: String = "", tool: String = "phone_location") throws -> WaitingForThePhone? {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Earlier"},
            {"id": "b", "role": "assistant", "content": "Yes."},
            {"id": "c", "role": "user", "content": "Remind me when I leave here"},
            {"id": "d", "role": "assistant", "content": "One moment.", "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "schedule_job", "arguments": "{}"}}]},
            {"id": "e", "role": "tool", "toolCallId": "t1", "content": "Done."},
            {"id": "f", "role": "activity", "activityType": "job_change", "content": {"text": "Job added."}},
            {"id": "g", "role": "assistant", "content": "And where are you?", "toolCalls": [
                {"id": "t2", "type": "function", "function": {"name": "\(tool)", "arguments": "{\\"a\\":1}"}}]}
            \(after)
        ], "times": {}}
        """
        return try ConversationHistory.conversation(from: Data(json.utf8)).waiting
    }

    func testAQuestionForThePhoneWithoutAnAnswerWaitsWithAllMarcelDidSoFar() throws {
        let waiting = try XCTUnwrap(try waiting())

        XCTAssertEqual([waiting.asked, waiting.row], ["c", "d"])
        XCTAssertEqual(waiting.reply.text, "One moment.\n\nAnd where are you?")
        XCTAssertEqual(waiting.reply.jobLines, ["Job added."])
        XCTAssertEqual(waiting.reply.steps.map(\.done), [true, false])
        XCTAssertEqual(waiting.reply.questionsForThePhone,
                       [Reply.Step(id: "t2", name: "phone_location", done: false, arguments: #"{"a":1}"#)])
    }

    func testAJobsNoteAfterTheQuestionDoesNotAnswerIt() throws {
        let note = #", {"id": "h", "role": "activity", "activityType": "job_note", "content": {"text": "Bins."}}"#
        XCTAssertEqual(try waiting(note)?.asked, "c")
    }

    func testNothingWaitsOnceThePhoneAnsweredOrTheMemberSaidSomethingElse() throws {
        XCTAssertNil(try waiting(#", {"id": "h", "role": "tool", "toolCallId": "t2", "content": "{}"}"#))
        XCTAssertNil(try waiting(#", {"id": "h", "role": "user", "content": "Never mind"}"#))
        XCTAssertNil(try ConversationHistory.conversation(from: Data(#"{"messages": [], "times": {}}"#.utf8)).waiting)
    }

    /// MAR-120: the sentence for a question that waits for the phone, read from the stored reply, on every phone.
    private func storedReply(waitingOn tool: String) throws -> [ChatMessage] {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Is it dry where I am"},
            {"id": "b", "role": "assistant", "content": "Let me look.", "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "\(tool)", "arguments": "{}"}}]}
        ], "times": {}}
        """
        return try ConversationHistory.messages(from: Data(json.utf8))
    }

    func testAStoredReplyThatWaitsForThePhoneSaysSoNotThatItNeedsApproval() throws {
        let rows = try storedReply(waitingOn: "phone_location")

        XCTAssertEqual(rows.last?.text, "Let me look.\n\nMarcel was waiting for an answer from your phone.")
    }

    func testAStoredReplyThatWaitsForTheCalendarOfThePhoneSaysSoToo() throws {
        let rows = try storedReply(waitingOn: "phone_calendar")

        XCTAssertEqual(rows.last?.text, "Let me look.\n\nMarcel was waiting for an answer from your phone.")
    }

    /// MAR-121 review: a real approval that is open is what the member must answer, so its card alone shows, even
    /// when the same reply also holds an unanswered question for the phone.
    func testAnOpenApprovalShowsItsCardNotThePhoneSentence() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Mail the plumber and is it dry?"},
            {"id": "b", "role": "assistant", "content": "Let me look.", "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "send_mail", "arguments": "{}"}},
                {"id": "t2", "type": "function", "function": {"name": "phone_location", "arguments": "{}"}}]}
        ], "times": {}, "questions": [{"id": "int-t1", "says": [{"words": "Send it?"}], "answer": null}]}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.last?.text, "Let me look.")
        XCTAssertEqual(rows.last?.approvals.map(\.id), ["int-t1"])
    }

    /// SAFE-1: after a mail or a page, Marcel asks before it looks at the phone. That question is a card, not a wait.
    func testAPhoneToolThatWasAskedAboutIsACardNotAWaitForThePhone() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Where am I?"},
            {"id": "b", "role": "assistant", "content": "Let me look.", "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "phone_location", "arguments": "{}"}}]}
        ], "times": {}, "questions": [
            {"id": "int-t1", "says": [{"words": "Look where this phone is?"}], "button": "Look", "answer": null}]}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.last?.text, "Let me look.")
        XCTAssertEqual(rows.last?.approvals.first?.button, "Look")
    }

    func testAStepThatWaitsForTheMembersYesDoesNotWaitForThePhone() throws {
        XCTAssertNil(try waiting(tool: "send_mail"))
    }

    /// MAR-259: what Marcel wrote of a reply the member stopped, as a real marcel-agent gives it.
    func testAStoppedReplyIsMarkedAsStopped() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Count to a hundred"},
            {"id": "e.0", "role": "assistant", "content": "Heard 1. ", "stopped": true},
            {"id": "b", "role": "user", "content": "Hello"},
            {"id": "f.0", "role": "assistant", "content": "Heard 2. Last: Hello"}
        ], "times": {}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["Count to a hundred", "Heard 1. ", "Hello", "Heard 2. Last: Hello"])
        XCTAssertEqual(rows.map(\.stopped), [false, true, false, false])
    }

    /// A tool Marcel was calling when the member stopped the reply was stopped with it: nothing waits for an answer.
    func testAStoppedReplyWaitsNeitherForTheMembersYesNorForThePhone() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "Mail the plumber and is it dry?"},
            {"id": "b", "role": "assistant", "content": "Let me look.", "stopped": true, "toolCalls": [
                {"id": "t1", "type": "function", "function": {"name": "send_mail", "arguments": "{}"}},
                {"id": "t2", "type": "function", "function": {"name": "phone_location", "arguments": "{}"}}]}
        ], "times": {}}
        """
        let conversation = try ConversationHistory.conversation(from: Data(json.utf8))

        XCTAssertEqual(conversation.messages.last?.text, "Let me look.")
        XCTAssertEqual(conversation.messages.last?.stopped, true)
        XCTAssertNil(conversation.waiting)
    }

    func testAnEmptyConversationIsEmptyAndSomethingElseIsRefused() throws {
        XCTAssertEqual(try ConversationHistory.messages(from: Data(#"{"messages": [], "times": {}}"#.utf8)), [])
        XCTAssertThrowsError(try ConversationHistory.messages(from: Data("<html>".utf8)))
    }
}
