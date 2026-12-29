import AvatarKit
import MarcelCore
import XCTest

@testable import MarcelChat

/// The conversation as the screen shows it: the history from the backend, your message at once, Marcel's reply
/// growing as it arrives, one reply at a time, and a message Marcel did not answer kept until it is sent again.
@MainActor
final class ChatModelTests: XCTestCase {
    private var transport: HandTransport!
    private var unsent: MemoryUnsentStore!
    private var model: ChatModel!
    private var clock: Date!

    override func setUp() async throws {
        transport = HandTransport()
        unsent = MemoryUnsentStore()
        clock = Date(timeIntervalSince1970: 1_797_152_400)
        model = makeModel()
    }

    private func makeModel() -> ChatModel {
        ChatModel(transport: transport, unsent: unsent, now: { [unowned self] in clock })
    }

    /// Waits until the model has caught up with what the transport said.
    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    private func texts() -> [String] { model.messages.map(\.text) }

    /// Sends a message and waits until the transport has it.
    @discardableResult
    private func send(_ text: String) async -> Task<Void, Never>? {
        model.draft = text
        let turn = model.send()
        await until("\(text) was sent") { transport.sent.last == text }
        return turn
    }

    // MARK: Sending

    func testSendingShowsYourMessageAtOnceAndEmptiesTheField() {
        model.draft = "What is for dinner?"

        model.send()

        XCTAssertEqual(model.messages.map(\.author), [.member])
        XCTAssertEqual(texts(), ["What is for dinner?"])
        XCTAssertEqual(model.messages.first?.time, clock)
        XCTAssertEqual(model.draft, "")
        XCTAssertEqual(model.status, .answering)
        XCTAssertEqual(model.statusWord, "answering")
    }

    func testTheMessageGoesToTheTransportWithoutSpaceAroundIt() async {
        model.draft = "  Hi Marcel \n"
        model.send()
        XCTAssertEqual(texts(), ["Hi Marcel"])
        await until("the text was sent") { transport.sent == ["Hi Marcel"] }
    }

    func testAnEmptyMessageIsNotSent() async {
        for nothing in ["", "   ", " \n\t "] {
            model.draft = nothing
            XCTAssertFalse(model.canSend)
            XCTAssertNil(model.send())
        }
        try? await Task.sleep(for: .milliseconds(20))
        XCTAssertTrue(model.messages.isEmpty)
        XCTAssertTrue(transport.sent.isEmpty)
        XCTAssertEqual(model.status, .here)
        XCTAssertNil(model.statusWord, "nothing to say while Marcel is simply here")
    }

    // MARK: The reply

    func testUntilTheFirstWordsMarcelThinksAndNoEmptyReplyShows() async {
        await send("Hi")
        transport.start()
        try? await Task.sleep(for: .milliseconds(10))

        XCTAssertEqual(model.avatar, .thinking)
        XCTAssertEqual(model.messages.count, 1, "only your message: no empty reply")
    }

    func testTheReplyGrowsAsItArrivesAndKeepsItsId() async {
        let turn = await send("Hi")

        transport.say("Hello")
        await until("the first words show") { texts() == ["Hi", "Hello"] }
        let id = model.messages[1].id
        XCTAssertEqual(model.messages[1].author, .marcel)
        XCTAssertEqual(model.messages[1].isArriving, true)
        XCTAssertEqual(model.avatar, .talking, "the giraffe talks while the words arrive")

        transport.say(", Emma!")
        transport.finish()
        await turn?.value

        XCTAssertEqual(texts(), ["Hi", "Hello, Emma!"])
        XCTAssertEqual(model.messages[1].id, id, "the list scrolls by id: a reply must keep its id")
        XCTAssertEqual(model.messages[1].isArriving, false)
        XCTAssertNil(model.messages[1].work, "no tool, no work line")
        XCTAssertEqual(model.status, .here)
        XCTAssertEqual(model.avatar, .idle)
    }

    func testAReplyWithAToolStepCarriesTheStepAndHowLongItTook() async {
        let turn = await send("Weather?")

        transport.useTool("weather")
        await until("the step shows") { model.messages.count == 2 }
        XCTAssertEqual(model.messages[1].work, Work(steps: ["weather"], started: clock, finished: nil))
        XCTAssertEqual(model.messages[1].work?.line(now: clock + 5), "Working · 5 s · 1 step")
        XCTAssertEqual(model.avatar, .working(1), "it works on its laptop while a tool runs")

        transport.toolDone("weather")
        clock += 6
        transport.say("Sunny.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages[1].text, "Sunny.")
        XCTAssertEqual(model.messages[1].work?.line(now: clock + 100), "Worked 6 s · 1 step")
    }

    func testAJobAddedShowsTheBackendsLineUnderTheReplyAsSoonAsItArrives() async {
        let turn = await send("Remind me of the bins")

        transport.useTool("schedule_job")
        transport.toolDone("schedule_job")
        transport.jobLine("Job added: every Monday at 08:00. Put the bins out.")
        await until("the line shows") { model.messages.count == 2 && !model.messages[1].jobLines.isEmpty }
        transport.say("I will remind you.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages[1].text, "I will remind you.")
        XCTAssertEqual(model.messages[1].jobLines, ["Job added: every Monday at 08:00. Put the bins out."])
    }

    func testAConnectionMarcelOffersIsItsCardUnderWhatMarcelSaid() async {
        let turn = await send("Read my mail")
        let mail = ConnectionOffer(connection: "mail", name: "Mail")

        transport.useTool("offer_connection")
        transport.toolDone("offer_connection")
        transport.offer(mail)
        await until("the card shows") { model.messages.count == 2 && !model.messages[1].offers.isEmpty }
        transport.say("Connect Mail on the card, then ask me again.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages[1].text, "Connect Mail on the card, then ask me again.")
        XCTAssertEqual(model.messages[1].offers, [mail])
        XCTAssertEqual(model.status, .here)
    }

    func testAnApprovalIsShownAsItsCardUnderWhatMarcelSaid() async {
        let turn = await send("Mail the plumber")
        transport.say("Here it is.")
        transport.useTool("send_mail")
        transport.askApproval()
        await turn?.value

        XCTAssertEqual(model.messages.last?.text, "Here it is.")
        XCTAssertEqual(model.messages.last?.approvals, [HandTransport.mailCard])
        XCTAssertEqual(model.status, .here)
    }

    // MARK: Answering a question (MAR-10)

    /// The conversation with an open card, as the backend gives it after a restart.
    private func withAnOpenQuestion() async {
        transport.conversationIs([
            ChatMessage(id: "a", author: .member, text: "Mail Ann"),
            ChatMessage(id: "b.0", author: .marcel, text: "Here it is.", approvals: [HandTransport.mailCard]),
        ])
        await model.reload()
    }

    func testAnOpenQuestionLoadedFromTheBackendIsAnOpenCard() async {
        await withAnOpenQuestion()

        XCTAssertEqual(model.messages.last?.approvals.first?.isOpen, true)
        XCTAssertTrue(model.canAnswer)
    }

    func testYesIsSentOnceAndTheCardShowsItWithoutButtons() async {
        await withAnOpenQuestion()

        let turn = model.answer("int-send_mail", yes: true)
        XCTAssertNotNil(turn)
        XCTAssertEqual(model.answeringQuestion, "int-send_mail")
        XCTAssertFalse(model.canAnswer)
        // A second tap while the first is on its way sends nothing.
        XCTAssertNil(model.answer("int-send_mail", yes: true))
        XCTAssertNil(model.answer("int-send_mail", yes: false))
        await until("the answer was sent") { self.transport.answers.count == 1 }
        transport.start()
        await until("the card is answered") { self.model.messages.first { $0.id == "b.0" }?.approvals.first?.answer == .yes }
        transport.say("Sent.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(transport.answers.map(\.question), ["int-send_mail"])
        XCTAssertEqual(transport.answers.map(\.yes), [true])
        XCTAssertNil(model.answeringQuestion)
        XCTAssertEqual(model.status, .here)
        XCTAssertGreaterThanOrEqual(transport.conversationLoads, 2, "loaded again, to show what the backend did")
    }

    func testNoIsSentAndMarcelsAnswerOnItShows() async {
        await withAnOpenQuestion()
        transport.conversationIs([])
        // The load after the turn keeps what is shown when it gives nothing new; here it is held off to look first.
        let turn = model.answer("int-send_mail", yes: false)
        await until("the answer was sent") { self.transport.answers.count == 1 }
        transport.start()
        transport.say("All right, I will not send it.")
        await until("Marcel answers") { self.model.messages.contains { $0.text == "All right, I will not send it." } }
        XCTAssertEqual(model.messages.first { $0.id == "b.0" }?.approvals.first?.answer, .no)
        transport.finish()
        await turn?.value

        XCTAssertEqual(transport.answers.map(\.yes), [false])
    }

    func testAQuestionThatIsNotOpenIsNotAnswered() async {
        transport.conversationIs([
            ChatMessage(id: "b.0", author: .marcel, text: "Done.",
                        approvals: [Approval(id: "int-x", sentence: [.words("Send it?")], answer: .yes)]),
        ])
        await model.reload()

        XCTAssertNil(model.answer("int-x", yes: true))
        XCTAssertNil(model.answer("int-unknown", yes: true))
        XCTAssertTrue(transport.answers.isEmpty)
    }

    /// The card as the backend gives it once it has this answer.
    private func theCard(answered answer: Approval.Answer) -> Approval {
        var card = HandTransport.mailCard
        card.answer = answer
        return card
    }

    func testAnAnswerTheBackendHadBeforeLoadsTheConversationAndIsNotSentAgain() async {
        await withAnOpenQuestion()
        // Answered on another phone meanwhile: the backend refuses the second answer, and its copy shows the first.
        transport.conversationIs([
            ChatMessage(id: "a", author: .member, text: "Mail Ann"),
            ChatMessage(id: "b.0", author: .marcel, text: "Here it is.", approvals: [theCard(answered: .yes)]),
        ])

        let turn = model.answer("int-send_mail", yes: true)
        await until("the answer was sent") { self.transport.answers.count == 1 }
        transport.breakOff(TransportError.busy)
        await turn?.value

        XCTAssertEqual(transport.answers.count, 1)
        XCTAssertGreaterThanOrEqual(transport.conversationLoads, 2)
        XCTAssertEqual(model.messages.first { $0.id == "b.0" }?.approvals.first?.answer, .yes)
        XCTAssertNil(model.answer("int-send_mail", yes: true), "the card shows the answer, with no buttons")
        XCTAssertTrue(model.canAnswer)
    }

    func testAYesWhoseTurnFailedSaysWhyAndTheCardThatItIsNotKnownWhetherItWasDone() async {
        await withAnOpenQuestion()
        let sentence = "Something went wrong. What you said yes to may have been done, and it will not be done again."
        // The backend keeps nothing of a failed turn (ADR-015); its card says it is not known whether it was done.
        transport.conversationIs([
            ChatMessage(id: "a", author: .member, text: "Mail Ann"),
            ChatMessage(id: "b.0", author: .marcel, text: "Here it is.", approvals: [theCard(answered: .notKnown)]),
        ])
        let arrives = slowLoad()

        let turn = model.answer("int-send_mail", yes: true)
        await until("the answer was sent") { self.transport.answers.count == 1 }
        transport.start()
        transport.fail(sentence)
        await until("the load after the turn is asked") { self.transport.conversationLoads == 2 }
        // Until the backend's copy is in, the sentence stands under the card.
        XCTAssertTrue(model.messages.contains { $0.text == sentence })
        XCTAssertEqual(model.status, .problem)
        transport.whileLoading = nil
        arrives()
        await turn?.value

        XCTAssertEqual(model.messages.first { $0.id == "b.0" }?.approvals.first?.answer, .notKnown)
        XCTAssertNil(model.answer("int-send_mail", yes: true), "not done again")
        XCTAssertEqual(transport.answers.count, 1)
    }

    // MARK: One reply at a time

    func testASecondMessageCannotBeSentWhileAReplyIsArriving() async {
        let first = await send("One")

        model.draft = "Two"
        XCTAssertFalse(model.canSend)
        XCTAssertNil(model.send())
        transport.say("Reply to one")
        await until("the reply shows") { model.messages.count == 2 }
        XCTAssertFalse(model.canSend)

        XCTAssertEqual(transport.sent, ["One"])
        XCTAssertEqual(model.draft, "Two", "what you typed is kept for when the reply is done")

        transport.finish()
        await first?.value
        XCTAssertTrue(model.canSend)
        XCTAssertNotNil(model.send())
        await until("the second text was sent") { transport.sent == ["One", "Two"] }
    }

    // MARK: Stopping a reply (MAR-259)

    func testStopEndsTheReplyKeepsWhatWasWrittenAndFreesTheMessageBox() async {
        let first = await send("Tell me a long story")
        XCTAssertTrue(model.canStop, "Marcel can be stopped while it thinks, before its first words")
        transport.say("Once upon ")
        await until("the reply shows") { model.messages.count == 2 }
        model.draft = "A short one"
        XCTAssertTrue(model.canStop)
        XCTAssertFalse(model.canSend)

        await model.stop()?.value
        await first?.value

        XCTAssertEqual(transport.stops, 1)
        XCTAssertEqual(texts(), ["Tell me a long story", "Once upon "])
        XCTAssertEqual(model.messages.map(\.stopped), [false, true])
        XCTAssertFalse(model.messages.contains(where: \.isArriving))
        XCTAssertTrue(model.unsent.isEmpty, "the backend kept the message: it is not offered again")
        XCTAssertEqual(model.status, .here)
        XCTAssertNil(model.statusWord)
        XCTAssertEqual(model.avatar, .idle)
        XCTAssertFalse(model.canStop)
        XCTAssertTrue(model.canSend)
        XCTAssertNotNil(model.send())
        await until("the next message was sent") { transport.sent == ["Tell me a long story", "A short one"] }
    }

    func testAStoppedReplyCountsAsShownSoItIsNotAnnounced() async {
        let first = await send("Tell me a long story")
        transport.say("Once upon ")
        await until("the reply shows") { model.messages.count == 2 }

        await model.stop()?.value
        await first?.value

        await until("the end was said to be shown") { transport.seen == ["r1"] }
    }

    func testStopIsNotThereWhileNoReplyIsArriving() async {
        XCTAssertFalse(model.canStop)
        XCTAssertNil(model.stop())
        let first = await send("Hello")
        transport.say("Hi")
        transport.finish()
        await first?.value

        XCTAssertFalse(model.canStop)
        XCTAssertNil(model.stop())
        XCTAssertEqual(transport.stops, 0)
        XCTAssertEqual(model.messages.map(\.stopped), [false, false])
    }

    // MARK: Stopping and cards together (MAR-259 with MAR-10)

    func testStoppingTheReplyToAYesKeepsTheCardAnsweredAndSendsTheYesNoMore() async {
        await withAnOpenQuestion()
        // As the backend gives it after the stop: the card answered yes, and what was written of the reply, stopped.
        let answered = Approval(id: "int-send_mail", sentence: HandTransport.mailCard.sentence, button: "Send",
                                details: HandTransport.mailCard.details, answer: .yes)
        transport.conversationIs([
            ChatMessage(id: "a", author: .member, text: "Mail Ann"),
            ChatMessage(id: "b.0", author: .marcel, text: "Here it is.", approvals: [answered]),
            ChatMessage(id: "c.0", author: .marcel, text: "Sending ", stopped: true),
        ])
        XCTAssertFalse(model.canStop, "an open card is no running reply: there is nothing to stop")

        let turn = model.answer("int-send_mail", yes: true)
        await until("the yes was sent") { self.transport.answers.count == 1 }
        transport.start()
        transport.say("Sending ")
        await until("the card is answered") { self.model.messages.first { $0.id == "b.0" }?.approvals.first?.answer == .yes }
        XCTAssertTrue(model.canStop)
        await model.stop()?.value
        await turn?.value

        XCTAssertEqual(transport.stops, 1)
        XCTAssertEqual(model.messages.first { $0.id == "b.0" }?.approvals.first?.answer, .yes)
        XCTAssertEqual(model.messages.last?.text, "Sending ")
        XCTAssertEqual(model.messages.last?.stopped, true)
        XCTAssertNil(model.answer("int-send_mail", yes: true), "an answered card has no buttons")
        XCTAssertEqual(transport.answers.count, 1)
        XCTAssertEqual(model.status, .here)
        XCTAssertFalse(model.canStop)
    }

    func testACardAfterAStoppedReplyIsOpenAndAnsweredOnce() async {
        let first = await send("Tell me a long story")
        transport.say("Once upon ")
        await until("the reply shows") { model.messages.count == 2 }
        await model.stop()?.value
        await first?.value

        let second = await send("Mail the plumber")
        transport.say("Here it is.", message: "m2")
        transport.useTool("send_mail")
        transport.askApproval()
        await second?.value

        XCTAssertEqual(model.messages.map(\.stopped), [false, true, false, false])
        XCTAssertEqual(model.messages.last?.approvals, [HandTransport.mailCard])
        XCTAssertTrue(model.canAnswer)
        XCTAssertFalse(model.canStop)
        let yes = model.answer(HandTransport.mailCard.id, yes: true)
        XCTAssertNil(model.answer(HandTransport.mailCard.id, yes: true))
        await until("the yes was sent") { self.transport.answers.count == 1 }
        transport.start()
        transport.say("Sent.")
        transport.finish()
        await yes?.value
        XCTAssertEqual(transport.answers.count, 1)
    }

    // MARK: A dropped connection

    func testWhileReconnectingMarcelIsOutOfReachAndTheReplayReplacesThePartialReply() async {
        let turn = await send("Count")
        transport.say("One, two, ")
        await until("the words show") { texts() == ["Count", "One, two, "] }

        transport.reconnecting()
        await until("out of reach") { model.status == .outOfReach }
        XCTAssertNil(model.statusWord, "said in the sentence, not under the avatar as well (MAR-208)")
        XCTAssertEqual(model.outOfReachLine, "Can't reach Marcel at home. Your messages are safe. Trying again.")

        transport.replayFromTheStart()
        transport.say("One, two, three.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(texts(), ["Count", "One, two, three."], "replaced, not added to")
        XCTAssertEqual(model.status, .here)
    }

    // MARK: Loading the conversation

    func testLoadingTheConversationReplacesWhatIsShownEvenWithOtherIds() async {
        let turn = await send("Hi")
        transport.say("Hello")
        transport.finish()
        await turn?.value
        let fromTheBackend = [
            ChatMessage(id: "msg-1", author: .member, text: "Hi"),
            ChatMessage(id: "01ab.0", author: .marcel, text: "Hello"),
        ]
        transport.conversationIs(fromTheBackend)

        await model.reload()

        XCTAssertEqual(model.messages, fromTheBackend, "replaced: the streamed rows had other ids")
    }

    func testAReplyStillBeingWrittenIsFollowedAndThenTheConversationLoadedAgain() async {
        // The app was closed while Marcel answered; on start the backend says a reply is still being written.
        let asked = ChatMessage(id: "msg-1", author: .member, text: "Count slowly")
        var reply = Reply()
        reply.apply(.text(messageId: "m", delta: "One, two."))
        reply.apply(.runFinished(interrupts: []))
        transport.latestTurnIs([.reply(reply)])
        let done = [asked, ChatMessage(id: "01.0", author: .marcel, text: "One, two.")]
        transport.conversationsAre([Conversation(messages: [asked], running: true),
                                    Conversation(messages: done, running: false)])

        await model.reload()

        XCTAssertEqual(transport.conversationLoads, 2, "loaded again once the reply was complete")
        XCTAssertEqual(model.messages, done)
        XCTAssertEqual(model.status, .here)
        XCTAssertTrue(model.canRetry, "nothing is running any more")
    }

    func testTheConversationIsNotReloadedWhileMarcelIsAnswering() async {
        await send("Hi")
        transport.conversationIs([ChatMessage(id: "x", author: .member, text: "Old")])

        await model.reload()

        XCTAssertEqual(transport.conversationLoads, 0)
        XCTAssertEqual(texts(), ["Hi"])
    }

    func testABackendOutOfReachWhenLoadingKeepsWhatIsShownAndSaysSo() async {
        transport.conversationIs([ChatMessage(id: "a", author: .member, text: "Hi")])
        await model.reload()
        transport.conversationFails(TransportError.unreachable)

        await model.reload()

        XCTAssertEqual(texts(), ["Hi"])
        XCTAssertEqual(model.status, .outOfReach)

        transport.conversationIs([ChatMessage(id: "a", author: .member, text: "Hi")])
        await model.reload()
        XCTAssertEqual(model.status, .here, "back in reach")
        XCTAssertNil(model.outOfReachLine, "and the sentence goes")
    }

    func testAPhoneTheBackendNoLongerKnowsIsSignedOut() async {
        transport.conversationFails(TransportError.signedOut)
        await model.reload()
        XCTAssertTrue(model.signedOut)
    }

    func testSignedOutDuringATurnIsSignedOutToo() async {
        let turn = await send("Hi")
        transport.breakOff(TransportError.signedOut)
        await turn?.value
        XCTAssertTrue(model.signedOut)
    }

    // MARK: A message Marcel did not answer

    func testAFailedTurnKeepsYourMessageAsUnsentWithTheReason() async {
        let turn = await send("Book the dentist")
        transport.say("Let me ")
        transport.fail("the model went away")
        await turn?.value

        XCTAssertEqual(texts(), [], "neither your message nor the half reply stays in the conversation")
        XCTAssertEqual(model.unsent.map(\.text), ["Book the dentist"])
        XCTAssertEqual(model.unsent.first?.reason, "the model went away")
        XCTAssertEqual(model.unsent.first?.code, "failed")
        XCTAssertEqual(model.status, .problem)
        XCTAssertEqual(model.statusWord, "ran into a problem")
        XCTAssertNil(model.outOfReachLine)
        XCTAssertEqual(unsent.load(), model.unsent, "kept on the phone")
    }

    func testAtTheDailyLimitTheMessageIsKeptButCannotBeTriedAgain() async {
        let turn = await send("Plan the holiday")
        transport.fail("You have reached today's spending limit. A parent can raise it.", code: "daily_limit")
        await turn?.value

        let kept = try! XCTUnwrap(model.unsent.first)
        XCTAssertEqual(kept.reason, "You have reached today's spending limit. A parent can raise it.")
        XCTAssertNil(model.tryAgain(kept.id))
        XCTAssertEqual(transport.sent, ["Plan the holiday"], "not sent again")
        model.dismiss(kept.id)
        XCTAssertTrue(model.unsent.isEmpty)
    }

    // MARK: The daily limit starts over (MAR-205)

    private let limit = "You have reached today's spending limit. A parent can raise it."

    func testAfterMidnightInTheFamilysTimeTryAgainIsThereForAMessageAtTheDailyLimit() async throws {
        let midnight = clock.addingTimeInterval(3600)
        let turn = await send("Plan the holiday")
        transport.fail(limit, code: "daily_limit", tryAgainAt: midnight)
        await turn?.value
        let kept = try XCTUnwrap(model.unsent.first)
        XCTAssertFalse(kept.canTryAgain)
        XCTAssertEqual(kept.tryAgainAt, midnight)
        XCTAssertEqual(unsent.load().first?.tryAgainAt, midnight, "kept for after a restart")

        clock = midnight.addingTimeInterval(-1)
        await model.reload()
        XCTAssertEqual(model.unsent.map(\.canTryAgain), [false], "one second before midnight")

        clock = midnight
        await model.reload()
        XCTAssertEqual(model.unsent.map(\.canTryAgain), [true])
        XCTAssertEqual(FailureLine(try XCTUnwrap(model.unsent.first)).offersTryAgain, true)
        XCTAssertEqual(model.unsent.first?.reason, limit, "behind What happened")
        XCTAssertEqual(unsent.load(), model.unsent)

        transport.conversationIs([])
        let again = model.tryAgain(kept.id)
        XCTAssertNotNil(again)
        await until("sent again") { transport.sent.count == 2 }
        transport.finish()
        await again?.value
    }

    func testTryAgainComesAtMidnightWhileTheAppIsOpen() async throws {
        let waited = Waited()
        model = ChatModel(transport: transport, unsent: unsent, now: { [unowned self] in clock },
                          waitForTheLimit: { duration in
                              waited.add(duration)
                              try await Task.sleep(for: .milliseconds(20))
                          })
        let turn = await send("Plan the holiday")
        transport.fail(limit, code: "daily_limit", tryAgainAt: clock.addingTimeInterval(90))
        await turn?.value
        XCTAssertEqual(model.unsent.map(\.canTryAgain), [false])

        clock = clock.addingTimeInterval(90)

        await until("Try again is there") { model.unsent.first?.canTryAgain == true }
        XCTAssertEqual(waited.all.first, .seconds(90))
    }

    func testAtTheLimitOfABackendThatSaysNoTimeTryAgainComesAtThePhonesMidnight() async throws {
        let turn = await send("Plan the holiday")
        transport.fail(limit, code: "daily_limit")
        await turn?.value

        let calendar = Calendar.current
        let midnight = calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: clock))
        XCTAssertEqual(model.unsent.first?.tryAgainAt, midnight)
    }

    func testAMessageAtTheLimitKeptFromYesterdayCanBeTriedAgainAfterARestart() {
        unsent.save([UnsentMessage(id: "y", text: "Plan the holiday", reason: limit, code: "daily_limit",
                                   tryAgainAt: clock.addingTimeInterval(-60))])

        XCTAssertEqual(makeModel().unsent.map(\.canTryAgain), [true])
    }

    func testWhileTextArrivesAfterAToolMarcelTalks() async {
        let turn = await send("Weather?")
        transport.useTool("weather")
        transport.toolDone("weather")
        transport.say("Sunny.")
        await until("the words show") { model.messages.last?.text == "Sunny." }
        XCTAssertEqual(model.avatar, .talking)
        transport.finish()
        await turn?.value
        XCTAssertEqual(model.avatar, .idle)
    }

    func testATurnThatCouldNotBeFollowedKeepsTheMessageToo() async {
        let turn = await send("Hi")
        transport.breakOff(TransportError.unreachable)
        await turn?.value

        XCTAssertEqual(model.unsent.map(\.text), ["Hi"])
        XCTAssertEqual(model.unsent.first?.reason, TransportError.unreachable.localizedDescription)
        XCTAssertEqual(model.status, .outOfReach)
    }

    func testUnsentMessagesAreThereAfterARestart() async {
        let turn = await send("Book the dentist")
        transport.fail("the model went away")
        await turn?.value

        let restarted = makeModel()

        XCTAssertEqual(restarted.unsent.map(\.text), ["Book the dentist"])
    }

    // MARK: The app closed before the turn was over (MAR-98)

    func testAMessageIsThereAfterTheAppClosedDuringTheTries() async {
        await send("Nora has swimming at five")
        transport.reconnecting()
        await until("out of reach") { model.status == .outOfReach }
        XCTAssertEqual(model.unsent, [], "still trying: it shows in the conversation only")

        let restarted = makeModel()

        XCTAssertEqual(restarted.unsent.map(\.text), ["Nora has swimming at five"])
        XCTAssertEqual(restarted.unsent.first?.canTryAgain, true)
        XCTAssertEqual(restarted.unsent.first?.reason, TransportError.unreachable.localizedDescription)
    }

    func testAMessageIsKeptFromBeforeTheFirstTryUntilItsAnswerIsOver() async {
        model.draft = "Buy milk"
        let turn = model.send()
        XCTAssertEqual(unsent.load().map(\.text), ["Buy milk"], "before anything was sent")
        await until("sent") { transport.sent == ["Buy milk"] }
        XCTAssertEqual(transport.sentAs.map(\.id), unsent.load().map(\.id), "under the id it is kept by")

        transport.say("Added.")
        await until("the reply shows") { texts().count == 2 }
        XCTAssertEqual(unsent.load().map(\.text), ["Buy milk"], "the backend keeps nothing of a turn that fails")
        XCTAssertEqual(unsent.load().first?.reason, TransportError.lost.localizedDescription)

        transport.finish()
        await turn?.value
        XCTAssertEqual(unsent.load(), [])
    }

    func testAMessageWhoseTurnWaitsForAYesIsNotKept() async {
        let turn = await send("Mail the plumber")
        transport.askApproval()
        await turn?.value
        XCTAssertEqual(unsent.load(), [])
    }

    /// The app closes after "Buy milk" was sent, before its answer. Gives back the id it was sent under.
    private func closeTheAppWhileSending() async -> String {
        await send("Buy milk")
        model = makeModel()
        return transport.sentAs[0].id
    }

    private func conversation(_ id: String, answered: Bool = true) -> [ChatMessage] {
        [ChatMessage(id: id, author: .member, text: "Buy milk")]
            + (answered ? [ChatMessage(id: "01.0", author: .marcel, text: "Added.")] : [])
    }

    func testAMessageTheBackendAnsweredWhileTheAppWasClosedShowsOnce() async {
        let id = await closeTheAppWhileSending()
        transport.conversationIs(conversation(id))

        await model.reload()

        XCTAssertEqual(model.messages, conversation(id))
        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load(), [])
    }

    func testAMessageTheBackendNeverGotStaysWithTryAgain() async {
        _ = await closeTheAppWhileSending()
        transport.conversationIs([ChatMessage(id: "00.0", author: .marcel, text: "Earlier")])

        await model.reload()

        XCTAssertEqual(model.unsent.map(\.text), ["Buy milk"])
        XCTAssertEqual(unsent.load(), model.unsent)
    }

    func testAMessageMarcelIsStillAnsweringShowsInTheConversationWithItsReply() async {
        let id = await closeTheAppWhileSending()
        var half = Reply()
        half.apply(.runStarted(runId: id))
        half.apply(.text(messageId: "m", delta: "Add"))
        transport.latestTurnIs([.reply(half)])
        transport.followingHangs = true
        // The backend adds the message to the conversation only once its turn is over.
        transport.conversationIs([], running: true)
        let load = Task { await model.reload() }

        await until("the reply shows") { texts() == ["Buy milk", "Add"] }
        XCTAssertEqual(model.unsent, [], "not under the conversation as well")
        XCTAssertEqual(unsent.load().map(\.id), [id], "still kept: the turn can fail")

        transport.conversationIs(conversation(id))
        model.wentAway()
        await load.value
        await model.cameBack()
        XCTAssertEqual(model.messages, conversation(id))
        XCTAssertEqual(unsent.load(), [])
    }

    // MARK: The question of a running turn (MAR-103)

    private func half(_ runId: String, asked: ChatMessage?, _ words: String = "") -> Reply {
        var half = Reply()
        half.apply(.runStarted(runId: runId, asked: asked))
        half.apply(.text(messageId: "m", delta: words))
        return half
    }

    func testAQuestionAskedOnAnotherPhoneShowsAboveTheAnswerThatIsBeingWritten() async {
        let question = ChatMessage(id: "q", author: .member, text: "Count slowly")
        let before = ChatMessage(id: "00.0", author: .marcel, text: "Earlier")
        transport.latestTurnIs([.reply(half("other", asked: question)), .reply(half("other", asked: question, "One,"))])
        transport.followingHangs = true
        transport.conversationIs([before], running: true)
        let load = Task { await model.reload() }

        await until("the answer shows") { texts() == ["Earlier", "Count slowly", "One,"] }
        XCTAssertEqual(model.messages[1].id, "q")
        XCTAssertEqual(model.messages[1].author, .member)
        XCTAssertEqual(model.status, .answering)
        XCTAssertEqual(unsent.load(), [], "the other phone keeps it")

        model.wentAway()
        await load.value
        let done = [before, question, ChatMessage(id: "01.0", author: .marcel, text: "One, two.")]
        transport.conversationIs(done)
        await model.cameBack()
        XCTAssertEqual(model.messages, done)
    }

    func testAQuestionShowsBeforeAnythingOfItsAnswerDoes() async {
        transport.latestTurnIs([.reply(half("other", asked: ChatMessage(id: "q", author: .member, text: "Think")))])
        transport.followingHangs = true
        transport.conversationIs([], running: true)
        let load = Task { await model.reload() }

        await until("the question shows") { texts() == ["Think"] }
        XCTAssertEqual(model.avatar, .thinking)
        model.wentAway()
        await load.value
    }

    func testAQuestionTheConversationAlreadyHoldsShowsOnce() async {
        // The turn ended between the backend saying it runs and giving the conversation.
        let question = ChatMessage(id: "q", author: .member, text: "Count slowly")
        transport.latestTurnIs([.reply(half("other", asked: question, "One,"))])
        transport.followingHangs = true
        transport.conversationIs([question], running: true)
        let load = Task { await model.reload() }

        await until("the answer shows") { texts().last == "One," }
        XCTAssertEqual(texts(), ["Count slowly", "One,"])
        model.wentAway()
        await load.value
    }

    func testThisPhonesOwnMessageShowsOnceWhenTheTurnNamesItToo() async {
        let id = await closeTheAppWhileSending()
        let question = ChatMessage(id: id, author: .member, text: "Buy milk")
        transport.latestTurnIs([.reply(half(id, asked: question)), .reply(half(id, asked: question, "Add"))])
        transport.followingHangs = true
        transport.conversationIs([], running: true)
        let load = Task { await model.reload() }

        await until("the answer shows") { texts().last == "Add" }
        XCTAssertEqual(texts(), ["Buy milk", "Add"])
        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load().map(\.id), [id])
        model.wentAway()
        await load.value
    }

    func testTheQuestionMarcelWasBusyWithShowsAboveItsAnswerToo() async {
        let question = ChatMessage(id: "q", author: .member, text: "Count slowly")
        transport.latestTurnIs([.reply(half("other", asked: question, "One,"))])
        transport.followingHangs = true
        let turn = await send("Hi")
        transport.breakOff(TransportError.busy)

        await until("the answer shows") { texts() == ["Count slowly", "One,"] }
        XCTAssertEqual(model.unsent.map(\.text), ["Hi"])
        model.wentAway()
        await turn?.value
    }

    /// Without its time, the line "Today" would come between the question and its answer.
    func testTheFirstQuestionOfTheDayStandsUnderTheDayLineWithItsAnswer() async {
        let yesterday = ChatMessage(id: "00.0", author: .marcel, text: "Earlier", time: clock - 86_400)
        for asked in [ChatMessage(id: "q", author: .member, text: "Buy milk"), nil] {
            (transport, unsent) = (HandTransport(), MemoryUnsentStore())
            if asked == nil { unsent.save([UnsentMessage(id: "q", text: "Buy milk", reason: "r")]) }
            model = makeModel()
            transport.latestTurnIs([.reply(half("q", asked: asked, "Add"))])
            transport.followingHangs = true
            transport.conversationIs([yesterday], running: true)
            let load = Task { await model.reload() }

            await until("the answer shows") { texts().last == "Add" }
            XCTAssertEqual(Feed.items(model.messages, now: clock).map(\.label),
                           ["Yesterday", "Earlier", "Today", "Buy milk", "Add"])
            model.wentAway()
            await load.value
        }
    }

    func testAMessageWhoseTurnFailsAfterTheAppOpenedAgainIsUnsentWithTheBackendsReason() async {
        let id = await closeTheAppWhileSending()
        var failed = Reply()
        failed.apply(.runStarted(runId: id))
        failed.apply(.runError(message: "Today's limit.", code: "daily_limit"))
        transport.latestTurnIs([.reply(failed)])
        transport.conversationsAre([Conversation(messages: [], running: true),
                                    Conversation(messages: [], running: false)])

        await model.reload()

        XCTAssertEqual(texts(), [])
        XCTAssertEqual(model.unsent.map(\.reason), ["Today's limit."])
        XCTAssertEqual(model.unsent.map(\.canTryAgain), [false])
        XCTAssertEqual(unsent.load(), model.unsent)
    }

    func testAMessageWhoseTurnFailedWhileTheAppWasAwayIsUnsentOnReturn() async {
        let turn = await send("Buy milk")
        transport.say("Let me")
        await until("the reply shows") { texts().count == 2 }
        model.wentAway()
        await turn?.value
        XCTAssertEqual(model.unsent, [])

        await model.cameBack()

        XCTAssertEqual(texts(), [])
        XCTAssertEqual(model.unsent.map(\.text), ["Buy milk"])
        XCTAssertEqual(model.unsent.first?.reason, TransportError.lost.localizedDescription)
    }

    func testAMessageLetGoOfIsStillKeptWhenAnotherIsSentBeforeTheConversationLoaded() async {
        let first = await send("Buy milk")
        transport.start()
        model.wentAway()
        await first?.value
        transport.conversationFails(TransportError.unreachable)
        await model.cameBack()

        let second = await send("And bread")
        XCTAssertEqual(unsent.load().map(\.text), ["Buy milk", "And bread"])
        transport.finish()
        await second?.value

        XCTAssertEqual(unsent.load().map(\.text), ["Buy milk"], "only the answered one is let go of")
    }

    func testAnEarlierTryThatArrivedAfterAllLetsGoOfTheUnsentMessage() async {
        unsent.save([UnsentMessage(id: "try-2", text: "Buy milk", reason: "r", earlier: ["try-1"])])
        model = makeModel()
        transport.conversationIs(conversation("try-1"))

        await model.reload()

        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load(), [])
    }

    func testAnEarlierTryThatArrivedAfterAllLetsGoOfTheMessageBeingSent() async {
        let first = await closeTheAppWhileSending()
        let again = model.tryAgain(first)
        await until("sent again") { transport.sent.count == 2 }
        transport.start()
        model.wentAway()
        await again?.value
        transport.conversationIs(conversation(first))

        await model.cameBack()

        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load(), [])
    }

    func testDismissingAnotherMessageKeepsTheOneBeingSent() async {
        unsent.save([UnsentMessage(id: "u", text: "Earlier", reason: "r")])
        model = makeModel()
        await send("Now")

        model.dismiss("u")

        XCTAssertEqual(unsent.load().map(\.text), ["Now"])
    }

    func testWhileMarcelIsAnsweringAMessageLetGoOfIsNotOfferedAgain() async {
        let turn = await send("What do I have tomorrow?")
        transport.start()
        model.wentAway()
        await turn?.value
        // The turn that carries the phone's answer has a run id of its own.
        var half = Reply()
        half.apply(.runStarted(runId: "another"))
        transport.latestTurnIs([.reply(half)])
        transport.followingHangs = true
        transport.conversationIs([], running: true)

        let back = Task { await model.cameBack() }
        await until("the reply is followed") { transport.follows == 1 }

        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load().map(\.text), ["What do I have tomorrow?"])
        model.wentAway()
        await back.value
    }

    func testTheProblemIsOverOnceTheMessageTurnsOutToBeAnswered() async {
        let turn = await send("Buy milk")
        transport.breakOff(TransportError.lost)
        await turn?.value
        XCTAssertEqual(model.status, .problem)
        transport.conversationIs(conversation(transport.sentAs[0].id))

        await model.reload()

        XCTAssertEqual(model.status, .here)
    }

    func testAnAnsweredMessageFurtherBackThanTheScreenLoadsIsNotUnsent() async {
        // A reply with many tool steps fills the newest messages by itself.
        let id = await closeTheAppWhileSending()
        transport.furtherBack = [id]
        transport.conversationIs([ChatMessage(id: "01.0", author: .marcel, text: "Added.")])

        await model.reload()

        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load(), [])
    }

    func testAMessageBeingAnsweredStaysInSightWhenTheReplyCannotBeFollowed() async {
        let turn = await send("Buy milk")
        transport.start()
        model.wentAway()
        await turn?.value
        // The backend adds the message to the conversation only once its turn is over; nothing of the reply arrives.
        transport.conversationIs([], running: true)
        transport.followingHangs = true

        let back = Task { await model.cameBack() }
        await until("the reply is followed") { transport.follows == 1 }

        XCTAssertEqual(texts(), ["Buy milk"])
        model.wentAway()
        await back.value
        XCTAssertEqual(texts(), ["Buy milk"])
    }

    // MARK: Trying again without sending twice (MAR-98)

    func testEachTryHasAnIdOfItsOwnAndNamesTheOnesBefore() async {
        let first = await send("Buy milk")
        transport.breakOff(TransportError.unreachable)
        await first?.value
        let second = model.tryAgain(model.unsent[0].id)
        await until("sent twice") { transport.sent.count == 2 }
        transport.breakOff(TransportError.unreachable)
        await second?.value
        model.tryAgain(model.unsent[0].id)
        await until("sent three times") { transport.sent.count == 3 }

        let ids = transport.sentAs.map(\.id)
        XCTAssertEqual(Set(ids).count, 3)
        XCTAssertEqual(transport.sentAs.map(\.earlier), [[], [ids[0]], [ids[0], ids[1]]])
        XCTAssertEqual(unsent.load().map(\.ids), [ids], "also after the app closes now")
    }

    func testTryingAgainAMessageThatHadArrivedShowsItOnceWithItsAnswer() async {
        let id = await closeTheAppWhileSending()
        let again = model.tryAgain(id)
        await until("asked") { transport.sent.count == 2 }
        transport.conversationIs(conversation(id))

        transport.breakOff(TransportError.alreadyArrived)
        await again?.value

        XCTAssertEqual(model.messages, conversation(id))
        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load(), [])
        XCTAssertEqual(model.status, .here)
    }

    func testTryingAgainAMessageMarcelIsAnsweringFollowsThatAnswer() async {
        let id = await closeTheAppWhileSending()
        var reply = Reply()
        reply.apply(.runStarted(runId: id, asked: ChatMessage(id: id, author: .member, text: "Buy milk")))
        reply.apply(.text(messageId: "m", delta: "Added."))
        reply.apply(.runFinished(interrupts: []))
        transport.latestTurnIs([.reply(reply)])
        transport.conversationFails(TransportError.unreachable)
        let again = model.tryAgain(id)
        await until("asked") { transport.sent.count == 2 }

        transport.breakOff(TransportError.busy)
        await again?.value

        XCTAssertEqual(texts(), ["Buy milk", "Added."], "also when the load after it fails")
        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load(), [])
    }

    // MARK: The phone's answer did not arrive (MAR-113)

    /// The conversation when Marcel asked the phone something for the message by this id, and waits for the answer.
    private func waitingForThePhone(_ id: String, running: Bool = false) -> Conversation {
        Conversation(messages: [ChatMessage(id: "00.0", author: .marcel, text: "Earlier"),
                                ChatMessage(id: id, author: .member, text: "What is the weather here?"),
                                ChatMessage(id: "01.0", author: .marcel, text: "Let me look.")],
                     running: running, waiting: WaitingForThePhone(asked: id, row: "01.0", reply: Reply()))
    }

    private func answered(_ id: String) -> [ChatMessage] {
        [ChatMessage(id: id, author: .member, text: "What is the weather here?"),
         ChatMessage(id: "01.0", author: .marcel, text: "Let me look.\n\nIt is dry.")]
    }

    func testAMessageWhosePhonesAnswerDidNotArriveStaysWithTryAgainAndShowsOnce() async {
        let turn = await send("What is the weather here?")
        transport.askThePhone()
        transport.breakOff(TransportError.unreachable)
        await turn?.value
        let id = transport.sentAs[0].id
        transport.conversationsAre([waitingForThePhone(id)])
        transport.furtherBack = [id]

        await model.reload()

        XCTAssertEqual(texts(), ["Earlier"], "under the conversation, not in it as well")
        XCTAssertEqual(model.unsent.map(\.text), ["What is the weather here?"])
        XCTAssertEqual(unsent.load(), model.unsent)

        let again = model.tryAgain(id)
        await until("asked again") { transport.sent.count == 2 }
        XCTAssertEqual(transport.sentAs[1].earlier, [id])
        transport.say("It is dry.")
        transport.finish()
        await again?.value
        XCTAssertEqual(texts(), ["Earlier", "What is the weather here?", "It is dry."])
        XCTAssertEqual(unsent.load(), [])
        transport.conversationIs(answered(id))
        await model.reload()
        XCTAssertEqual(model.messages, answered(id))
        XCTAssertEqual(model.unsent, [])
    }

    func testAMessageWaitingForThePhoneWhenTheAppClosedIsOfferedAgain() async {
        let turn = await send("What is the weather here?")
        transport.start()
        transport.askThePhone()
        let id = transport.sentAs[0].id
        await until("it arrived") { unsent.load().first?.reason == TransportError.lost.localizedDescription }
        model = makeModel()
        transport.conversationsAre([waitingForThePhone(id)])

        await model.reload()

        XCTAssertEqual(texts(), ["Earlier"])
        XCTAssertEqual(model.unsent.map(\.ids), [[id]])
        XCTAssertEqual(model.unsent.first?.canTryAgain, true)
        XCTAssertEqual(unsent.load(), model.unsent)
        turn?.cancel()
    }

    func testAMessageWaitingForThePhoneSinceAnEarlierTryShowsOnceToo() async {
        unsent.save([UnsentMessage(id: "try-2", text: "What is the weather here?", reason: "r", earlier: ["try-1"])])
        model = makeModel()
        transport.conversationsAre([waitingForThePhone("try-1")])

        await model.reload()

        XCTAssertEqual(texts(), ["Earlier"])
        XCTAssertEqual(model.unsent.map(\.ids), [["try-1", "try-2"]])
    }

    func testAMessageWaitingForThePhoneThatThisPhoneDoesNotKeepStaysInTheConversation() async {
        let conversation = waitingForThePhone("from-another-phone")
        transport.conversationsAre([conversation])

        await model.reload()

        XCTAssertEqual(model.messages, conversation.messages)
        XCTAssertEqual(model.unsent, [])
    }

    func testWhileMarcelWorksOnThePhonesAnswerTheMessageShowsOnceInTheConversation() async {
        unsent.save([UnsentMessage(id: "q", text: "What is the weather here?", reason: "r")])
        model = makeModel()
        // The turn that carries the phone's answer has a run id of its own.
        transport.latestTurnIs([.reply(half("another", asked: nil, "It is"))])
        transport.followingHangs = true
        transport.conversationsAre([waitingForThePhone("q", running: true)])
        let load = Task { await model.reload() }

        await until("the answer shows") { texts() == ["Earlier", "What is the weather here?", "It is"] }
        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load().map(\.id), ["q"], "still kept: the turn can fail")

        model.wentAway()
        await load.value
        transport.conversationsAre([waitingForThePhone("q")])
        await model.cameBack()
        XCTAssertEqual(model.unsent.map(\.id), ["q"], "that turn failed: offered again")
        XCTAssertEqual(texts(), ["Earlier"])
    }

    func testTryingAgainSendsTheTextAgainAndForgetsTheUnsentOne() async {
        let failed = await send("Book the dentist")
        transport.fail("the model went away")
        await failed?.value
        let id = try! XCTUnwrap(model.unsent.first?.id)

        let again = model.tryAgain(id)
        await until("sent again") { transport.sent == ["Book the dentist", "Book the dentist"] }

        XCTAssertTrue(model.unsent.isEmpty)
        XCTAssertEqual(unsent.load().map(\.text), ["Book the dentist"], "kept until Marcel has answered (MAR-98)")
        XCTAssertEqual(texts(), ["Book the dentist"])
        XCTAssertEqual(model.status, .answering)
        transport.say("Done.")
        transport.finish()
        await again?.value
        XCTAssertEqual(texts(), ["Book the dentist", "Done."])
        XCTAssertEqual(unsent.load(), [])
    }

    func testTryingAgainWaitsForTheReplyThatIsArriving() async {
        unsent.save([UnsentMessage(id: "u", text: "Earlier", reason: "r")])
        model = makeModel()
        await send("Now")

        XCTAssertNil(model.tryAgain("u"))
        XCTAssertEqual(model.unsent.map(\.id), ["u"])
    }

    func testDismissingForgetsTheMessageAndTheProblem() async {
        let turn = await send("Hi")
        transport.fail("the model went away")
        await turn?.value

        model.dismiss(model.unsent[0].id)

        XCTAssertTrue(model.unsent.isEmpty)
        XCTAssertEqual(unsent.load(), [])
        XCTAssertEqual(model.status, .here)
    }

    func testABusyBackendFollowsTheRunningTurnReloadsAndKeepsYourMessage() async {
        var earlier = Reply()
        earlier.apply(.runStarted(runId: "run-earlier"))
        earlier.apply(.text(messageId: "e", delta: "The earlier answer."))
        earlier.apply(.runFinished(interrupts: []))
        transport.latestTurnIs([.reply(earlier)])
        let history = [
            ChatMessage(id: "msg-0", author: .member, text: "Earlier question"),
            ChatMessage(id: "01.0", author: .marcel, text: "The earlier answer."),
        ]
        transport.conversationIs(history)

        let turn = await send("Hi")
        transport.breakOff(TransportError.busy)
        await turn?.value

        XCTAssertEqual(model.messages, history, "the conversation as the backend has it")
        XCTAssertEqual(model.unsent.map(\.text), ["Hi"])
        await until("the earlier turn, followed to its end, is shown") { transport.seen == ["run-earlier"] }
        XCTAssertEqual(model.unsent.first?.reason, TransportError.busy.localizedDescription)
    }

    // MARK: Going away (PUSH-1)

    func testGoingAwayLetsGoOfTheReplySoTheBackendKnowsNobodyIsWatching() async {
        // Without this the phone keeps the connection open in the background, the backend counts the
        // reply as seen, and no notification is sent.
        let turn = await send("Tell me a story")
        transport.say("Once upon")
        await until("the reply shows") { texts().count == 2 }

        model.wentAway()
        await turn?.value

        XCTAssertTrue(transport.letGo, "the connection to the backend is closed")
        XCTAssertEqual(model.messages.last?.isArriving, false)
        XCTAssertEqual(model.unsent, [], "the turn goes on at the backend: nothing is lost")
        XCTAssertEqual(model.status, .here)
        XCTAssertTrue(model.canRetry, "nothing runs on the phone any more")
    }

    // MARK: Saying a reply was shown (PUSH-3)

    func testAReplyShownToItsEndIsSaidToBeShownSoTheBackendDoesNotAnnounceIt() async {
        let turn = await send("Hi")
        transport.say("Hello")
        await until("the reply shows") { texts().count == 2 }
        XCTAssertEqual(transport.seen, [], "not before its end")

        transport.finish()
        await turn?.value

        await until("said to be shown") { transport.seen == ["r1"] }
    }

    func testSayingAReplyWasShownDoesNotHoldUpTheChat() async {
        transport.seenHangs = true
        let turn = await send("Hi")
        transport.say("Hello")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.status, .here)
        model.draft = "Next"
        XCTAssertTrue(model.canSend, "the member can write again before the backend has taken the word")
        transport.answerSeen()
    }

    func testAReplyCutOffWithoutItsEndIsNotSaidToBeShown() async {
        let turn = await send("Hi")
        transport.say("Hel")
        await until("the reply shows") { texts().count == 2 }

        transport.hangUp()
        await turn?.value
        try? await Task.sleep(for: .milliseconds(20))

        XCTAssertEqual(transport.seen, [])
    }

    func testAReplyThatEndedJustAsTheAppWentAwayIsNotSaidToBeShown() async {
        let turn = await send("Hi")
        transport.say("Hello")
        transport.end()
        await until("the end shows") { model.messages.last?.isArriving == false }

        model.wentAway()
        transport.hangUp()
        await turn?.value
        try? await Task.sleep(for: .milliseconds(20))

        XCTAssertEqual(transport.seen, [])
        XCTAssertEqual(unsent.load(), [], "its end was heard, so the message is not kept (MAR-98)")
    }

    func testAReplyThatFailedOrWaitsForAYesIsShownToo() async {
        let failed = await send("One")
        transport.fail("Something went wrong.")
        await failed?.value
        await until("the failed one is shown") { transport.seen == ["r1"] }
        let asks = await send("Two")
        transport.askApproval()
        await asks?.value

        await until("both are shown") { transport.seen == ["r1", "r2"] }
    }

    func testAReplyLeftWhenTheAppWentAwayIsNotSaidToBeShown() async {
        let turn = await send("Tell me a story")
        transport.say("Once upon")
        await until("the reply shows") { texts().count == 2 }

        model.wentAway()
        await turn?.value

        XCTAssertEqual(transport.seen, [])
    }

    func testAReplyStillBeingWrittenWhenTheAppOpensIsShownOnceFollowedToItsEnd() async {
        var reply = Reply()
        reply.apply(.runStarted(runId: "run-earlier"))
        reply.apply(.text(messageId: "m", delta: "One, two."))
        reply.apply(.runFinished(interrupts: []))
        transport.latestTurnIs([.reply(reply)])
        transport.conversationsAre([Conversation(messages: [], running: true),
                                    Conversation(messages: [], running: false)])

        await model.reload()

        await until("the followed one is shown") { transport.seen == ["run-earlier"] }
    }

    func testBackFromAwayTheReplyIsLoadedAsTheBackendFinishedIt() async {
        let turn = await send("Tell me a story")
        transport.say("Once upon")
        await until("the reply shows") { texts().count == 2 }
        model.wentAway()
        await turn?.value
        let done = [ChatMessage(id: "msg-1", author: .member, text: "Tell me a story"),
                    ChatMessage(id: "01.0", author: .marcel, text: "Once upon a time.")]
        transport.conversationIs(done)

        await model.reload()

        XCTAssertEqual(model.messages, done)
    }

    func testGoingAwayBeforeTheBackendTookTheMessageWaitsUntilItHas() async {
        // Send and pocket the phone: letting go now could lose the message, which is in no unsent list.
        let turn = await send("Buy milk")

        model.wentAway()
        try? await Task.sleep(for: .milliseconds(20))
        XCTAssertFalse(transport.letGo, "not before the backend has the message")

        transport.start()
        await turn?.value
        XCTAssertTrue(transport.letGo, "let go as soon as the turn is there")
        XCTAssertEqual(model.unsent, [])
    }

    func testGoingAwayWhileReconnectingWaitsUntilTheTurnIsFoundAgain() async {
        let turn = await send("Buy milk")
        transport.start()
        transport.reconnecting()
        await until("out of reach") { model.status == .outOfReach }

        model.wentAway()
        try? await Task.sleep(for: .milliseconds(20))
        XCTAssertFalse(transport.letGo, "the transport is still finding out whether the message arrived")

        transport.replayFromTheStart()
        await turn?.value
        XCTAssertTrue(transport.letGo)
    }

    func testGoingAwayWhileThePhoneAnswersWaitsUntilTheAnswerIsTaken() async {
        // Letting go here would leave Marcel waiting for an answer nobody posts.
        let turn = await send("What do I have tomorrow?")
        transport.start()
        transport.askThePhone()
        try? await Task.sleep(for: .milliseconds(20))

        model.wentAway()
        try? await Task.sleep(for: .milliseconds(20))
        XCTAssertFalse(transport.letGo)

        transport.say("You have a dentist at nine.")
        await turn?.value
        XCTAssertTrue(transport.letGo)
    }

    func testComingBackBeforeTheBackendTookTheMessageKeepsListening() async {
        let turn = await send("Buy milk")
        model.wentAway()
        await model.reload()

        transport.start()
        transport.say("Added.")
        transport.finish()
        await turn?.value

        XCTAssertFalse(transport.letGo)
        XCTAssertEqual(texts(), ["Buy milk", "Added."])
    }

    func testGoingAwayBetweenRepliesChangesNothing() async {
        let turn = await send("Hi")
        transport.say("Hello")
        transport.finish()
        await turn?.value

        model.wentAway()

        XCTAssertFalse(transport.letGo)
        XCTAssertEqual(texts(), ["Hi", "Hello"])
    }

    // MARK: Coming back (MAR-67)

    func testComingBackLeavesAnUnsentMessageInTheField() async {
        model.draft = "Buy mi"
        model.wentAway()
        transport.conversationIs([ChatMessage(id: "01.0", author: .marcel, text: "The bins go out tonight.")])

        await model.cameBack()

        XCTAssertEqual(texts(), ["The bins go out tonight."])
        XCTAssertEqual(model.draft, "Buy mi")
    }

    func testComingBackBeforeTheReplyWasQuiteLetGoOfStillLoadsIt() async {
        // iOS can stop the app between letting go of the reply and tidying up after it. Both then happen on return.
        await send("Tell me a story")
        transport.say("Once upon")
        await until("the reply shows") { texts().count == 2 }
        let done = [ChatMessage(id: "msg-1", author: .member, text: "Tell me a story"),
                    ChatMessage(id: "01.0", author: .marcel, text: "Once upon a time.")]
        transport.conversationIs(done)

        model.wentAway()
        await model.cameBack()

        XCTAssertEqual(model.messages, done, "the reply once, as the backend finished it")
        XCTAssertTrue(model.canRetry)
    }

    func testComingBackWhileTheReplyIsStillListenedToLetsItGoOnAndLoadsWhatCameAfterIt() async {
        let turn = await send("Buy milk")
        model.wentAway()
        let back = Task { await model.cameBack() }
        try? await Task.sleep(for: .milliseconds(20))
        XCTAssertEqual(transport.conversationLoads, 0, "not over a reply that is arriving")
        let done = [ChatMessage(id: "msg-1", author: .member, text: "Buy milk"),
                    ChatMessage(id: "01.0", author: .marcel, text: "Added."),
                    ChatMessage(id: "02.0", author: .marcel, text: "The bins go out tonight.")]
        transport.conversationIs(done)

        transport.start()
        transport.say("Added.")
        transport.finish()
        await turn?.value
        await back.value

        XCTAssertFalse(transport.letGo)
        XCTAssertEqual(model.messages, done)
    }

    func testAReplyFollowedOnReturnIsLetGoOfAndFoundAgainOnTheNextReturn() async {
        let asked = ChatMessage(id: "msg-1", author: .member, text: "Count slowly")
        let done = [asked, ChatMessage(id: "01.0", author: .marcel, text: "One, two.")]
        transport.followingHangs = true
        transport.conversationsAre([Conversation(messages: [asked], running: true),
                                    Conversation(messages: done, running: false)])
        model.wentAway()
        let first = Task { await model.cameBack() }
        await until("the running reply is followed") { transport.follows == 1 }

        model.wentAway()
        await model.cameBack()
        await first.value

        XCTAssertEqual(transport.conversationLoads, 2)
        XCTAssertEqual(model.messages, done)
        XCTAssertEqual(model.status, .here)
        XCTAssertTrue(model.canRetry)
    }

    func testAFollowedReplyLetGoOfNoLongerShowsAsArrivingWhenTheNextLoadFails() async {
        var half = Reply()
        half.apply(.text(messageId: "m", delta: "One,"))
        transport.latestTurnIs([.reply(half)])
        transport.followingHangs = true
        transport.conversationIs([], running: true)
        let following = Task { await model.reload() }
        await until("the half reply shows") { texts() == ["One,"] }
        transport.conversationFails(TransportError.unreachable)

        model.wentAway()
        await following.value
        XCTAssertEqual(transport.conversationLoads, 1, "nothing in the background")
        await model.cameBack()

        XCTAssertEqual(model.messages.map(\.isArriving), [false])
        XCTAssertEqual(model.status, .outOfReach)
    }

    func testGoingAwayAgainWhileWaitingForTheReplyLoadsOnlyOnTheNextReturn() async {
        let turn = await send("Buy milk")
        model.wentAway()
        let back = Task { await model.cameBack() }
        try? await Task.sleep(for: .milliseconds(20))
        model.wentAway()
        transport.start()
        await turn?.value
        await back.value
        XCTAssertEqual(transport.conversationLoads, 0, "not in the background")

        await model.cameBack()
        XCTAssertEqual(transport.conversationLoads, 1)
    }

    // MARK: Going away while an earlier reply is followed after "busy" (MAR-69)

    private let earlier = [ChatMessage(id: "msg-0", author: .member, text: "Count slowly"),
                           ChatMessage(id: "01.0", author: .marcel, text: "One, two.")]

    /// Sends "Hi" while the backend is still writing "One, two." for another phone, and follows that reply half-way.
    private func sendWhileBusy() async -> Task<Void, Never>? {
        var half = Reply()
        half.apply(.runStarted(runId: "run-earlier"))
        half.apply(.text(messageId: "e", delta: "One,"))
        transport.latestTurnIs([.reply(half)])
        transport.followingHangs = true
        let turn = await send("Hi")
        transport.breakOff(TransportError.busy)
        await until("the earlier reply is followed") { texts() == ["One,"] }
        return turn
    }

    func testGoingAwayWhileAnEarlierReplyIsFollowedAfterBusyLetsGoOfItAndShowsItOnReturn() async {
        let turn = await sendWhileBusy()

        model.wentAway()
        await until("the connection to the backend is closed") { transport.letGo }
        // Waiting for a turn that is still listened to would never end.
        guard transport.letGo else { return }
        await turn?.value

        XCTAssertEqual(transport.conversationLoads, 0, "not in the background")
        XCTAssertEqual(transport.seen, [], "not shown to its end, so the backend announces it")
        XCTAssertEqual(model.messages.map(\.isArriving), [false])
        XCTAssertEqual(model.status, .problem, "the message was not sent")
        XCTAssertTrue(model.canRetry)

        transport.conversationIs(earlier)
        await model.cameBack()

        XCTAssertEqual(model.messages, earlier, "the reply once, as the backend finished it")
        XCTAssertEqual(transport.conversationLoads, 1)
        XCTAssertEqual(model.unsent.map(\.text), ["Hi"])
    }

    func testComingStraightBackFromAReplyFollowedAfterBusyLoadsIt() async {
        // iOS can stop the app between letting go of the reply and tidying up after it.
        _ = await sendWhileBusy()
        transport.conversationIs(earlier)

        model.wentAway()
        let back = Task { await model.cameBack() }
        await until("the finished reply shows") { model.messages == earlier }
        guard model.messages == earlier else { return }
        await back.value

        XCTAssertEqual(transport.conversationLoads, 1)
        XCTAssertTrue(model.canRetry)
    }

    func testABusyAnswerThatComesInTheBackgroundDoesNotFollowTheEarlierReplyThere() async {
        let turn = await send("Hi")
        model.wentAway()

        transport.breakOff(TransportError.busy)
        await turn?.value

        XCTAssertEqual(transport.follows, 0, "followed in the background, it counts as watched")
        XCTAssertEqual(transport.conversationLoads, 0)
        XCTAssertEqual(model.unsent.map(\.text), ["Hi"])

        transport.conversationIs(earlier)
        await model.cameBack()
        XCTAssertEqual(model.messages, earlier)
    }

    /// Holds the answer of the next load until the test lets it through.
    private func slowLoad() -> () -> Void {
        let (gate, hold) = AsyncStream<Void>.makeStream()
        transport.whileLoading = { for await _ in gate {} }
        return { hold.finish() }
    }

    func testAMessageSentWhileTheReturnLoadIsOnItsWayDoesNotHideWhatCameMeanwhile() async {
        let note = ChatMessage(id: "01.0", author: .marcel, text: "The bins go out tonight.")
        transport.conversationIs([note])
        let arrives = slowLoad()
        model.wentAway()
        let back = Task { await model.cameBack() }
        await until("the load is asked") { transport.conversationLoads == 1 }
        let turn = await send("Buy milk")
        transport.whileLoading = nil
        arrives()
        await back.value
        let all = [note, ChatMessage(id: "msg-1", author: .member, text: "Buy milk"),
                   ChatMessage(id: "02.0", author: .marcel, text: "Added.")]
        transport.conversationIs(all)

        transport.say("Added.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages, all)
        XCTAssertEqual(transport.conversationLoads, 2)
    }

    func testANoteAnnouncedWhileMarcelAnswersShowsOnceTheReplyIsOver() async {
        let turn = await send("Hi")
        await model.reload()
        let all = [ChatMessage(id: "msg-1", author: .member, text: "Hi"),
                   ChatMessage(id: "01.0", author: .marcel, text: "Hello"),
                   ChatMessage(id: "02.0", author: .marcel, text: "The bins go out tonight.")]
        transport.conversationIs(all)

        transport.say("Hello")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages, all)
    }

    func testALoadOvertakenByAWholeTurnDoesNotTakeTheTurnAway() async {
        let arrives = slowLoad()
        let load = Task { await model.reload() }
        await until("the load is asked") { transport.conversationLoads == 1 }
        transport.whileLoading = nil
        let turn = await send("Hi")
        let all = [ChatMessage(id: "msg-1", author: .member, text: "Hi"),
                   ChatMessage(id: "01.0", author: .marcel, text: "Hello")]
        // As on the backend, which has both before it says the turn is over.
        transport.conversationIs(all)
        transport.say("Hello")
        transport.finish()
        await turn?.value

        arrives()
        await load.value

        XCTAssertEqual(model.messages, all)
    }

    func testAnOlderLoadThatAnswersLastDoesNotReplaceANewerOne() async {
        let arrives = slowLoad()
        let older = Task { await model.reload() }
        await until("the load is asked") { transport.conversationLoads == 1 }
        transport.whileLoading = nil
        let note = ChatMessage(id: "01.0", author: .marcel, text: "The bins go out tonight.")
        transport.conversationIs([note])
        await model.reload()

        arrives()
        await older.value

        XCTAssertEqual(model.messages, [note])
    }

    func testGoingAwayWhileTheConversationLoadsDoesNotFollowTheReplyInTheBackground() async {
        // Followed in the background, the reply would count as watched and not be announced (PUSH-1).
        let asked = [ChatMessage(id: "msg-1", author: .member, text: "Count slowly")]
        transport.conversationsAre([Conversation(messages: asked, running: true),
                                    Conversation(messages: asked, running: false)])
        transport.whileLoading = { [model] in await model!.wentAway() }

        await model.reload()

        XCTAssertEqual(transport.follows, 0)
        XCTAssertEqual(texts(), ["Count slowly"])
        XCTAssertTrue(model.canRetry)
    }

    func testTryAgainIsOfferedOnlyBetweenReplies() async {
        XCTAssertTrue(model.canRetry)
        let turn = await send("Hi")
        XCTAssertFalse(model.canRetry)
        transport.finish()
        await turn?.value
        XCTAssertTrue(model.canRetry)
    }

    // MARK: The sheet

    func testTheSheetShowsTheBackendAddressAsAPersonReadsIt() {
        XCTAssertEqual(PhoneSheet.address(URL(string: "https://marcel.example.org")!), "marcel.example.org")
        XCTAssertEqual(PhoneSheet.address(URL(string: "http://127.0.0.1:7499")!), "http://127.0.0.1:7499")
        XCTAssertEqual(PhoneSheet.address(URL(string: "https://example.org:8443/marcel")!), "example.org:8443/marcel")
    }
}

/// The waits for the daily limit a test was asked for.
private final class Waited: @unchecked Sendable {
    private let lock = NSLock()
    private var asked: [Duration] = []
    var all: [Duration] { lock.withLock { asked } }
    func add(_ duration: Duration) { lock.withLock { asked.append(duration) } }
}
