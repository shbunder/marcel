import MarcelCore
import XCTest

@testable import MarcelChat

/// The conversation could not be loaded: the app tries again by itself while it is in front, and after every reply
/// (MAR-102).
@MainActor
final class LoadingAgainTests: XCTestCase {
    private var transport: HandTransport!
    private var pause: HandPause!
    private var unsent: MemoryUnsentStore!
    private var model: ChatModel!
    private let earlier = [ChatMessage(id: "msg-0", author: .member, text: "Nora has swimming at five"),
                           ChatMessage(id: "01.0", author: .marcel, text: "I will remember.")]

    override func setUp() async throws {
        (transport, pause, unsent) = (HandTransport(), HandPause(), MemoryUnsentStore())
        model = makeModel()
    }

    private func makeModel() -> ChatModel {
        ChatModel(transport: transport, unsent: unsent, pause: { [pause] in try await pause!.wait($0) })
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<1000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    /// Long enough for anything that was going to happen.
    private func aMoment() async { try? await Task.sleep(for: .milliseconds(20)) }

    private func texts() -> [String] { model.messages.map(\.text) }

    private func send(_ text: String) async -> Task<Void, Never>? {
        model.draft = text
        let turn = model.send()
        await until("\(text) was sent") { transport.sent.last == text }
        return turn
    }

    /// The app opens while the home server is out of reach, and waits for its next try.
    private func openOutOfReach(_ error: Error = TransportError.unreachable) async {
        transport.conversationFails(error)
        await model.reload()
        await until("it waits for the next try") { pause.asked.count == 1 }
    }

    /// The wait is over, and the next one has started.
    private func failsAgain() async {
        let before = pause.asked.count
        pause.isOver()
        await until("it waits for another try") { pause.asked.count == before + 1 }
    }

    func testTheConversationShowsByItselfOnceTheHomeServerIsBack() async {
        await openOutOfReach()
        XCTAssertEqual(model.status, .outOfReach)
        transport.conversationIs(earlier)
        model.draft = "Buy mi"

        pause.isOver()

        await until("the conversation shows") { model.messages == earlier }
        XCTAssertEqual(model.status, .here)
        XCTAssertEqual(model.draft, "Buy mi")
        await aMoment()
        XCTAssertEqual(pause.asked.count, 1, "loaded, so no more tries")
        XCTAssertEqual(transport.conversationLoads, 2)
    }

    func testItTriesAgainAtThePaceOfABrokenReplyAndKeepsTheLongestWait() async {
        await openOutOfReach()
        for _ in 0..<6 { await failsAgain() }

        XCTAssertEqual(pause.asked, [1, 2, 4, 8, 15, 15, 15].map { .seconds($0) })
        XCTAssertEqual(BackendTransport.retryDelays, [1, 2, 4, 8, 15].map { .seconds($0) })
        XCTAssertEqual(transport.conversationLoads, 7, "one load for each wait")
        XCTAssertEqual(model.status, .outOfReach)
    }

    func testTheNextTimeItIsOutOfReachTheWaitsStartOver() async {
        await openOutOfReach()
        await failsAgain()
        transport.conversationIs(earlier)
        pause.isOver()
        await until("the conversation shows") { model.messages == earlier }

        transport.conversationFails(TransportError.unreachable)
        await model.reload()
        await until("it waits again") { pause.asked.count == 3 }

        XCTAssertEqual(pause.asked.last, .seconds(1))
        XCTAssertEqual(model.messages, earlier, "what was loaded stays on screen")
    }

    /// A server behind a proxy answers with an error, not with nothing, while it starts.
    func testAServerThatIsStillStartingIsTriedAgainToo() async {
        await openOutOfReach(TransportError.refused(502))
        XCTAssertEqual(model.status, .problem)
        transport.conversationIs(earlier)

        pause.isOver()

        await until("the conversation shows") { model.messages == earlier }
        XCTAssertEqual(model.status, .here)
    }

    func testTheProblemOfALoadIsOverOnceItLoadsAlsoWithAnUnsentMessage() async {
        for away in [false, true] {
            (transport, pause) = (HandTransport(), HandPause())
            unsent.save([UnsentMessage(text: "are you back", reason: "r")])
            model = makeModel()
            await openOutOfReach(TransportError.refused(502))
            XCTAssertEqual(model.status, .problem)
            transport.conversationIs(earlier)

            if away {
                model.wentAway()
                await model.cameBack()
            } else {
                pause.isOver()
            }

            await until("the conversation shows") { model.messages == earlier }
            XCTAssertEqual(model.status, .here, "away: \(away)")
            XCTAssertEqual(model.unsent.count, 1)
        }
    }

    func testTheProblemOfAMessageStaysWhenTheConversationLoadsAfterIt() async {
        await openOutOfReach()
        let turn = await send("are you back")
        transport.conversationIs(earlier)

        transport.fail("the model went away")
        await turn?.value

        XCTAssertEqual(model.messages, earlier)
        XCTAssertEqual(model.unsent.map(\.text), ["are you back"])
        XCTAssertEqual(model.status, .problem)
    }

    func testWithoutATestToEndItTheWaitTakesItsTime() async {
        model = ChatModel(transport: transport)
        transport.conversationFails(TransportError.unreachable)
        await model.reload()
        try? await Task.sleep(for: .milliseconds(300))
        XCTAssertEqual(transport.conversationLoads, 1, "the first wait is a second")

        for _ in 0..<40 where transport.conversationLoads < 2 { try? await Task.sleep(for: .milliseconds(100)) }
        XCTAssertGreaterThanOrEqual(transport.conversationLoads, 2)
        model.wentAway()
    }

    func testARefusedPairingIsNotOutOfReachAndIsNotTriedAgain() async {
        transport.conversationFails(TransportError.signedOut)

        await model.reload()
        await aMoment()

        XCTAssertTrue(model.signedOut)
        XCTAssertNotEqual(model.status, .outOfReach)
        XCTAssertEqual(pause.asked, [])
    }

    func testAPairingRefusedOnALaterTryStopsTheTries() async {
        await openOutOfReach()
        transport.conversationFails(TransportError.signedOut)

        pause.isOver()
        await until("signed out") { model.signedOut }
        await aMoment()

        XCTAssertEqual(pause.asked.count, 1)
    }

    // MARK: Only in front

    func testInTheBackgroundItDoesNotTryAndComingBackLoadsAtOnce() async {
        await openOutOfReach()
        await failsAgain()

        model.wentAway()
        await until("the wait is stopped") { pause.cancelled == 1 }
        await aMoment()
        XCTAssertEqual(transport.conversationLoads, 2, "nothing in the background")

        await model.cameBack()
        await until("it waits again") { pause.asked.count == 3 }
        XCTAssertEqual(transport.conversationLoads, 3)
        XCTAssertEqual(pause.asked.last, .seconds(1), "the waits start over")
    }

    func testComingBackInReachSaysSo() async {
        await openOutOfReach()
        model.wentAway()
        transport.conversationIs(earlier)

        await model.cameBack()

        XCTAssertEqual(model.messages, earlier)
        XCTAssertEqual(model.status, .here)
    }

    func testALoadThatFailsAfterDisconnectingIsNotTriedAgain() async {
        transport.conversationFails(TransportError.unreachable)
        transport.whileLoading = { [model] in await model!.forgetEverything() }

        await model.reload()
        await aMoment()

        XCTAssertEqual(pause.asked, [])
    }

    func testALoadThatFailsInTheBackgroundIsNotTriedAgainThere() async {
        transport.conversationFails(TransportError.unreachable)
        transport.whileLoading = { [model] in await model!.wentAway() }

        await model.reload()
        await aMoment()

        XCTAssertEqual(pause.asked, [])
    }

    func testADisconnectedPhoneStopsTrying() async {
        await openOutOfReach()

        model.forgetEverything()
        await until("the wait is stopped") { pause.cancelled == 1 }
        await model.reload()
        await aMoment()

        XCTAssertEqual(transport.conversationLoads, 1, "whoever pairs next has another token")
    }

    // MARK: With a message

    func testAfterAnAnsweredMessageTheEarlierConversationShowsToo() async {
        await openOutOfReach()
        let turn = await send("are you back")
        let all = earlier + [ChatMessage(id: transport.sentAs[0].id, author: .member, text: "are you back"),
                             ChatMessage(id: "02.0", author: .marcel, text: "Yes.")]
        transport.conversationIs(all)

        transport.say("Yes.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages, all, "without waiting for the next try")
        XCTAssertEqual(model.status, .here)
        await until("the wait is stopped") { pause.cancelled == 1 }
    }

    func testOnceLoadedAnAnsweredMessageLoadsNothingMore() async {
        await openOutOfReach()
        transport.conversationIs(earlier)
        pause.isOver()
        await until("the conversation shows") { model.messages == earlier }

        let turn = await send("are you back")
        transport.finish()
        await turn?.value

        XCTAssertEqual(transport.conversationLoads, 2)
    }

    func testAMessageAnsweredWhileALoadHangsDoesNotWaitForThatLoad() async {
        // As when the home server was switched off: nothing answers, and nothing says so for a long time.
        let (gate, hold) = AsyncStream<Void>.makeStream()
        transport.conversationFails(TransportError.unreachable)
        transport.whileLoading = { for await _ in gate {} }
        let hanging = Task { await model.reload() }
        await until("the load is asked") { transport.conversationLoads == 1 }
        transport.whileLoading = nil
        let turn = await send("are you back")
        let all = earlier + [ChatMessage(id: transport.sentAs[0].id, author: .member, text: "are you back"),
                             ChatMessage(id: "02.0", author: .marcel, text: "Yes.")]
        transport.conversationIs(all)

        transport.say("Yes.")
        transport.finish()
        await turn?.value
        XCTAssertEqual(model.messages, all)

        hold.finish()
        await hanging.value
        await aMoment()
        XCTAssertEqual(model.status, .here, "a newer load already answered for the one that failed")
        XCTAssertEqual(pause.asked, [])
    }

    func testATryDuringAReplyWaitsForTheReplyAndLeavesItsStatus() async {
        await openOutOfReach()
        let turn = await send("are you back")
        pause.isOver()
        await aMoment()

        XCTAssertEqual(transport.conversationLoads, 1, "not over a reply that is arriving")
        XCTAssertEqual(model.status, .answering)
        XCTAssertEqual(texts(), ["are you back"])

        transport.conversationIs(earlier)
        transport.finish()
        await turn?.value
        XCTAssertEqual(model.messages, earlier)
    }

    func testALoadThatFailsWhileMarcelAnswersDoesNotSayOutOfReach() async {
        let (gate, hold) = AsyncStream<Void>.makeStream()
        transport.conversationFails(TransportError.unreachable)
        transport.whileLoading = { for await _ in gate {} }
        let load = Task { await model.reload() }
        await until("the load is asked") { transport.conversationLoads == 1 }
        transport.whileLoading = nil
        let turn = await send("are you back")

        hold.finish()
        await load.value
        XCTAssertEqual(model.status, .answering)

        transport.conversationIs(earlier)
        transport.finish()
        await turn?.value
        XCTAssertEqual(model.messages, earlier)
    }

    func testAMessageThatFailedMeanwhileShowsOnceUnderTheConversation() async {
        await openOutOfReach()
        let turn = await send("are you back")
        transport.breakOff(TransportError.unreachable)
        await turn?.value
        XCTAssertEqual(model.status, .outOfReach)
        await until("it waits again") { pause.asked.count == 2 }
        await aMoment()
        XCTAssertEqual(pause.asked, [.seconds(1), .seconds(2)], "one wait, not one for the message as well")
        transport.conversationIs(earlier)

        pause.isOver()

        await until("the conversation shows") { model.messages == earlier }
        XCTAssertEqual(model.unsent.map(\.text), ["are you back"])
        XCTAssertEqual(unsent.load(), model.unsent)
    }

    /// Kept from before the app was closed (MAR-98).
    func testAKeptMessageTheBackendHadAnsweredShowsOnceWhenTheConversationLoadsByItself() async {
        unsent.save([UnsentMessage(id: "msg-0", text: "Nora has swimming at five", reason: "r")])
        model = makeModel()
        await openOutOfReach()
        XCTAssertEqual(model.unsent.count, 1)
        transport.conversationIs(earlier)

        pause.isOver()

        await until("the conversation shows") { model.messages == earlier }
        XCTAssertEqual(model.unsent, [])
        XCTAssertEqual(unsent.load(), [])
    }

    // MARK: After a message that could not be sent (MAR-116)

    /// The conversation is there, the home server goes out of reach, and a message cannot be sent.
    private func failToSend() async {
        transport.conversationIs(earlier)
        await model.reload()
        transport.conversationFails(TransportError.unreachable)
        let turn = await send("are you there")
        transport.breakOff(TransportError.unreachable)
        await turn?.value
        await until("it waits for the next try") { pause.asked.count == 1 }
    }

    func testOutOfReachGoesAwayByItselfAfterAMessageThatCouldNotBeSentAndTheMessageStays() async {
        await failToSend()
        XCTAssertEqual(model.status, .outOfReach)
        XCTAssertEqual(model.messages, earlier)
        transport.conversationIs(earlier)

        pause.isOver()

        await until("back in reach") { model.status == .here }
        XCTAssertEqual(model.messages, earlier)
        XCTAssertEqual(model.unsent.map(\.text), ["are you there"])
        XCTAssertEqual(model.unsent.map(\.canTryAgain), [true])
        XCTAssertEqual(unsent.load(), model.unsent)
        XCTAssertEqual(transport.sent, ["are you there"], "sending again is for the member to decide")
        await aMoment()
        XCTAssertEqual(pause.asked.count, 1, "loaded, so no more tries")
    }

    func testAfterAMessageThatCouldNotBeSentItTriesAtTheSameCalmPace() async {
        await failToSend()
        for _ in 0..<5 { await failsAgain() }

        XCTAssertEqual(pause.asked, [1, 2, 4, 8, 15, 15].map { .seconds($0) })
        XCTAssertEqual(model.status, .outOfReach)
    }

    func testAMessageThatFailedForAnotherReasonIsNotFollowedByTries() async {
        transport.conversationIs(earlier)
        await model.reload()
        let turn = await send("are you there")
        transport.breakOff(TransportError.lost)
        await turn?.value
        await aMoment()

        XCTAssertEqual(pause.asked, [])
        XCTAssertEqual(model.status, .problem)
    }

    func testASecondMessageThatFailsDoesNotMakeItTryTwiceAsOften() async {
        await failToSend()
        let turn = await send("hello?")
        transport.breakOff(TransportError.unreachable)
        await turn?.value

        await until("the first wait is stopped") { pause.cancelled == 1 }
        await until("the second wait has started") { pause.asked.count == 2 }
        await aMoment()
        XCTAssertEqual(pause.asked.count, 2)
        XCTAssertEqual(model.unsent.map(\.text), ["are you there", "hello?"])
    }

    func testAMessageThatFailsInTheBackgroundIsNotFollowedByTriesThere() async {
        transport.conversationIs(earlier)
        await model.reload()
        let turn = await send("are you there")
        model.wentAway()
        transport.breakOff(TransportError.unreachable)
        await turn?.value
        await aMoment()
        XCTAssertEqual(pause.asked, [])
        XCTAssertEqual(transport.conversationLoads, 1)

        await model.cameBack()
        XCTAssertEqual(model.status, .here)
        XCTAssertEqual(model.unsent.map(\.text), ["are you there"])
    }

    // MARK: For someone reading

    func testATryThatBringsNothingNewLeavesTheReaderWhereTheyAre() async {
        transport.conversationIs(earlier)
        await model.reload()
        await openOutOfReach()
        transport.conversationIs(earlier)

        pause.isOver()
        await until("back in reach") { model.status == .here }

        XCTAssertEqual(model.messages, earlier, "the screen moves only for something new")
    }
}
