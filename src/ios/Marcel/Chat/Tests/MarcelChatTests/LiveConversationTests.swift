import MarcelCore
import XCTest

@testable import MarcelChat

/// What is said on one of the member's phones shows by itself on another that is open (MAR-160, ADR-026 point 8):
/// while the app is in front, it keeps the backend's live stream open and loads the conversation on each change.
@MainActor
final class LiveConversationTests: XCTestCase {
    private var transport: HandTransport!
    private var pause: HandPause!
    private var model: ChatModel!

    private let hello = ChatMessage(id: "m1", author: .member, text: "Is it bin day?")
    private let answer = ChatMessage(id: "m1.0", author: .marcel, text: "Yes, the green one.")
    private let later = ChatMessage(id: "m2", author: .member, text: "And tomorrow?")
    private let laterAnswer = ChatMessage(id: "m2.0", author: .marcel, text: "Nothing tomorrow.")

    override func setUp() async throws {
        (transport, pause) = (HandTransport(), HandPause())
        transport.isLive = true
        model = ChatModel(transport: transport, pause: { [pause] in try await pause!.wait($0) })
    }

    override func tearDown() async throws {
        model.wentAway()
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    private func aMoment() async { try? await Task.sleep(for: .milliseconds(30)) }

    /// The app opens, loads, and the backend tells its newest number down the stream it opened.
    private func open() async {
        await model.reload()
        await until("the live stream is open") { transport.liveOpenNow == 1 }
        transport.changed(1)
        await until("the number on opening is loaded") { transport.conversationLoads == 2 }
    }

    func testAMessageAndItsAnswerFromAnotherPhoneShowWithoutTouchingThisOne() async {
        await open()
        model.draft = "Half-typed"
        transport.conversationIs([hello, answer])

        transport.changed(2)

        await until("the other phone's message shows") { model.messages == [hello, answer] }
        XCTAssertEqual(model.draft, "Half-typed", "what this phone was typing stays")
        XCTAssertEqual(model.status, .here)
    }

    func testEachChangeShowsOnceAndInTheOrderItWasSaid() async {
        await open()
        transport.conversationIs([hello])
        transport.changed(2)
        await until("the first message shows") { model.messages == [hello] }
        transport.conversationIs([hello, answer, later, laterAnswer])
        transport.changed(3)
        transport.changed(4)

        await until("everything shows") { model.messages.count == 4 }
        await aMoment()

        XCTAssertEqual(model.messages, [hello, answer, later, laterAnswer])
    }

    func testAnAnswerStillBeingWrittenOnTheOtherPhoneIsFollowedAsItArrives() async {
        await open()
        transport.followingIsByHand = true
        transport.conversationIs([hello], running: true)

        transport.changed(2)
        await until("the running answer is followed") { transport.follows == 1 }
        transport.replayFromTheStart()
        transport.say("Yes, the ")

        await until("the words so far show") { model.messages.last?.text == "Yes, the " }
        XCTAssertEqual(model.status, .answering)
        transport.conversationIs([hello, answer])
        transport.finish()
        await until("the whole answer shows as the backend kept it") { model.messages == [hello, answer] }
    }

    func testInTheBackgroundTheStreamIsClosedAndComingBackOpensItAndShowsWhatWasMissed() async {
        await open()

        model.wentAway()
        await until("the stream is closed") { transport.liveOpenNow == 0 }
        transport.conversationIs([hello, answer])
        await model.cameBack()

        XCTAssertEqual(model.messages, [hello, answer])
        await until("the stream is open again") { transport.liveOpenNow == 1 }
        XCTAssertEqual(transport.liveOpens, 2)
    }

    func testADroppedStreamIsOpenedAgainAndWhatWasSaidMeanwhileShows() async {
        await open()

        transport.liveDrops()
        await until("it waits before opening again") { pause.asked.count == 1 }
        XCTAssertEqual(pause.asked, [BackendTransport.retryDelays[0]])
        transport.conversationIs([hello, answer])
        pause.isOver()
        await until("the stream is open again") { transport.liveOpens == 2 && transport.liveOpenNow == 1 }
        transport.changed(2)

        await until("what was said while it was off shows") { model.messages == [hello, answer] }
    }

    func testWhileOutOfReachItTriesAgainAtTheSlowingPaceAndNumbersStartItOver() async {
        await open()
        for _ in 0..<3 {
            let before = pause.asked.count
            transport.liveDrops(TransportError.unreachable)
            await until("it waits") { pause.asked.count == before + 1 }
            pause.isOver()
            await until("it opens again") { transport.liveOpens == before + 2 }
        }
        XCTAssertEqual(pause.asked, Array(BackendTransport.retryDelays.prefix(3)))

        transport.changed(1)
        transport.liveDrops()
        await until("it waits once more") { pause.asked.count == 4 }
        XCTAssertEqual(pause.asked.last, BackendTransport.retryDelays[0], "heard from it, so the waits start over")
    }

    func testATokenTakenBackSignsThisPhoneOut() async {
        await open()
        transport.liveDrops(TransportError.signedOut)
        await until("signed out") { model.signedOut }
        await aMoment()
        XCTAssertEqual(transport.liveOpens, 1, "not opened again")
    }

    func testDisconnectingClosesTheStream() async {
        await open()
        model.forgetEverything()
        await until("the stream is closed") { transport.liveOpenNow == 0 }
        await model.reload()
        await aMoment()
        XCTAssertEqual(transport.liveOpens, 1)
    }

    func testAChangeWhileThisPhoneIsAnsweredIsLoadedOnceTheAnswerIsOver() async {
        await open()
        model.draft = "Is it bin day?"
        model.send()
        transport.start()
        transport.say("Yes, the green one.")
        transport.changed(2)
        await aMoment()
        XCTAssertEqual(transport.conversationLoads, 2, "nothing is loaded while the answer arrives")

        transport.conversationIs([hello, answer])
        transport.finish()

        await until("the conversation is loaded as the backend kept it") { model.messages == [hello, answer] }
        XCTAssertEqual(transport.conversationLoads, 3)
    }

    func testAStandInWithoutAStreamOpensNothing() async {
        transport.isLive = false
        await model.reload()
        await aMoment()
        XCTAssertEqual(transport.liveOpens, 0)
        XCTAssertEqual(pause.asked, [])
    }
}
