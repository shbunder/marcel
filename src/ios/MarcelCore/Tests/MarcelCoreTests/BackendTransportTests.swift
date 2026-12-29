import Foundation
import XCTest

@testable import MarcelCore

/// The real transport against a pretend marcel-agent that answers with recorded streams.
final class BackendTransportTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var transport: BackendTransport!
    private let address = URL(string: "https://marcel.example.org")!

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        transport = BackendTransport(address: address, tokens: tokens, session: server.session,
                                     retryDelays: [.zero, .zero, .zero])
    }

    /// A recorded stream, as if it belonged to the turn with this run id.
    private func recorded(_ name: String, runId: String) throws -> String {
        let text = try ReplyTests.lines(name).joined(separator: "\n")
        return text.replacingOccurrences(of: #""runId":"run-\d+""#, with: "\"runId\":\"\(runId)\"",
                                         options: .regularExpression)
    }

    /// Answers `POST /agent` with a recorded stream for the turn that was posted.
    private func answerTurns(with name: String, breaks: Bool = false) {
        server.on("POST /agent") { [unowned self] request in
            let runId = request.json?["runId"] as? String ?? "?"
            return .stream(try! recorded(name, runId: runId), breaks: breaks)
        }
    }

    /// Answers `GET /agent` with a recorded stream for the last turn posted.
    private func answerCatchUp(with name: String, breaks: Bool = false) {
        server.on("GET /agent") { [unowned self] _ in
            let posted = server.requests.last { $0.method == "POST" }
            let runId = posted?.json?["runId"] as? String ?? "?"
            return .stream(try! recorded(name, runId: runId), breaks: breaks)
        }
    }

    private func updates(_ stream: AsyncThrowingStream<TurnUpdate, Error>) async throws -> [TurnUpdate] {
        var all: [TurnUpdate] = []
        for try await update in stream { all.append(update) }
        return all
    }

    private func replies(_ updates: [TurnUpdate]) -> [Reply] {
        updates.compactMap { if case .reply(let reply) = $0 { reply } else { nil } }
    }

    private func failure(of stream: AsyncThrowingStream<TurnUpdate, Error>) async -> Error? {
        do {
            _ = try await updates(stream)
            return nil
        } catch {
            return error
        }
    }

    // MARK: Sending

    func testAMessageIsPostedTheWayMarcelAgentExpects() async throws {
        answerTurns(with: "plain-reply.sse")

        _ = try await updates(transport.send("Hello Marcel"))

        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.method, "POST")
        XCTAssertEqual(request.path, "/agent")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.headers["Accept-Language"], "en", "the app says which language the member reads")
        let body = try XCTUnwrap(request.json)
        XCTAssertEqual(body["threadId"] as? String, "from-the-app")
        XCTAssertEqual((body["tools"] as? [Any])?.count, 0)
        XCTAssertEqual((body["context"] as? [Any])?.count, 0)
        let messages = try XCTUnwrap(body["messages"] as? [[String: Any]])
        XCTAssertEqual(messages.count, 1)
        XCTAssertEqual(messages[0]["role"] as? String, "user")
        XCTAssertEqual(messages[0]["content"] as? String, "Hello Marcel")
        XCTAssertFalse((messages[0]["id"] as? String ?? "").isEmpty)
        XCTAssertFalse((body["runId"] as? String ?? "").isEmpty)
    }

    func testSayingATurnWasShownNamesItsRunId() async throws {
        server.on("POST /agent/seen", .status(204))

        await transport.seen("run-7")

        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual("\(request.method) \(request.path)", "POST /agent/seen")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(request.headers["Accept-Language"], "en")
        XCTAssertEqual(request.headers["Content-Type"], "application/json")
        XCTAssertEqual(request.json?["runId"] as? String, "run-7")
    }

    func testSayingATurnWasShownWhileOfflineFailsQuietly() async {
        server.on("POST /agent/seen", .offline)

        await transport.seen("run-7")

        XCTAssertEqual(server.requests.count, 1, "tried once: the backend then announces the reply, which is harmless")
    }

    /// MAR-259: the member's stop goes to the backend, which stops whatever of theirs is running.
    func testStoppingATurnAsksTheBackendToStopIt() async throws {
        server.on("POST /agent/stop", .status(204))

        await transport.stopTurn()

        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual("\(request.method) \(request.path)", "POST /agent/stop")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
    }

    func testStoppingATurnWhileOfflineFailsQuietly() async {
        server.on("POST /agent/stop", .offline)

        await transport.stopTurn()

        XCTAssertEqual(server.requests.count, 1, "tried once: the reply then simply goes on")
    }

    func testEveryMessageAndTurnGetsAFreshId() async throws {
        answerTurns(with: "plain-reply.sse")

        _ = try await updates(transport.send("One"))
        _ = try await updates(transport.send("Two"))

        let bodies = server.requests.compactMap(\.json)
        let runs = bodies.compactMap { $0["runId"] as? String }
        let ids = bodies.compactMap { ($0["messages"] as? [[String: Any]])?.first?["id"] as? String }
        XCTAssertEqual(Set(runs).count, 2)
        XCTAssertEqual(Set(ids).count, 2)
    }

    func testAMessageAndItsTurnGoUnderTheIdItWasGiven() async throws {
        answerTurns(with: "plain-reply.sse")

        _ = try await updates(transport.send("One", id: "the-id", earlier: []))

        XCTAssertEqual(server.requests.map(\.path), ["/agent"], "a new message is not looked up first")
        XCTAssertEqual(server.requests.first?.json?["runId"] as? String, "the-id")
        let messages = server.requests.first?.json?["messages"] as? [[String: Any]]
        XCTAssertEqual(messages?.first?["id"] as? String, "the-id")
    }

    // MARK: A message sent before (MAR-98)

    private func conversation(holding id: String, running: Bool = false) -> StubServer.Answer {
        .status(200, #"{"messages": [{"id": "\#(id)", "role": "user", "content": "Hi"}], "times": {}, "running": \#(running)}"#)
    }

    private func posts() -> Int { server.requests.filter { $0.method == "POST" }.count }

    func testAMessageTheBackendHasIsNotSentAgain() async {
        server.on("GET /conversation", conversation(holding: "try-1"))

        let error = await failure(of: transport.send("Hi", id: "try-3", earlier: ["try-1", "try-2"]))

        XCTAssertEqual(error as? TransportError, .alreadyArrived)
        XCTAssertEqual(posts(), 0)
        XCTAssertEqual(server.requests.first?.query, "limit=200", "as far back as the backend gives")
    }

    func testWhichOfTheseMessagesTheBackendHasIsLookedUpAsFarBackAsItGives() async throws {
        server.on("GET /conversation", conversation(holding: "try-1"))

        let there = try await transport.has(["try-1", "try-2"])

        XCTAssertEqual(there, ["try-1"])
        XCTAssertEqual(server.requests.first?.query, "limit=200")
    }

    func testAMessageTheBackendDoesNotHaveIsSentUnderItsNewId() async throws {
        server.on("GET /conversation", conversation(holding: "another"))
        answerTurns(with: "plain-reply.sse")

        let last = replies(try await updates(transport.send("Hi", id: "try-2", earlier: ["try-1"]))).last

        XCTAssertEqual(last?.outcome, .finished)
        XCTAssertEqual(server.requests.map { "\($0.method) \($0.path)" }, ["GET /conversation", "POST /agent"])
        XCTAssertEqual(server.requests.last?.json?["runId"] as? String, "try-2")
    }

    func testWhileMarcelIsAnsweringAnEarlierTryMayBeWhatItAnswersSoNothingIsSent() async {
        server.on("GET /conversation", conversation(holding: "another", running: true))

        let error = await failure(of: transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(error as? TransportError, .busy)
        XCTAssertEqual(posts(), 0)
    }

    func testTheBackendIsAskedAgainWhileItIsOutOfReachAndThenTheMessageIsSent() async throws {
        server.on("GET /conversation", .offline, .offline, conversation(holding: "another"))
        answerTurns(with: "plain-reply.sse")

        let all = try await updates(transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(all.filter { $0 == .reconnecting }.count, 2)
        XCTAssertEqual(posts(), 1)
    }

    func testLookingAMessageUpOnAPhoneTheBackendNoLongerKnowsIsSignedOutAtOnce() async {
        server.on("GET /conversation", .status(401))

        let error = await failure(of: transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(error as? TransportError, .signedOut)
        XCTAssertEqual(server.requests.count, 1)
    }

    func testWhenNobodyCanTellWhetherItArrivedItIsNotSent() async {
        server.on("GET /conversation", .offline)

        let error = await failure(of: transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(error as? TransportError, .unreachable)
        XCTAssertEqual(server.requests.count, 4, "at once, and once per delay")
        XCTAssertEqual(posts(), 0)
    }

    func testTheReplyGrowsUpdateByUpdateAndEndsFinished() async throws {
        answerTurns(with: "plain-reply.sse")

        let replies = replies(try await updates(transport.send("Hello")))

        let texts = replies.map(\.text).reduce(into: [String]()) { if $0.last != $1 { $0.append($1) } }
        XCTAssertEqual(texts, ["", "One, ", "One, two, ", "One, two, three, ", "One, two, three, four, ",
                               "One, two, three, four, five, ", "One, two, three, four, five, done."])
        XCTAssertEqual(replies.last?.outcome, .finished)
    }

    func testAToolStepComesThrough() async throws {
        answerTurns(with: "tool-step.sse")

        let last = replies(try await updates(transport.send("Weather?"))).last

        XCTAssertEqual(last?.steps.map(\.name), ["weather"])
        XCTAssertEqual(last?.text, "It is sunny in Ghent, 12 degrees.")
    }

    func testAFailedTurnEndsTheStreamWithTheBackendsWordsNotWithAnError() async throws {
        answerTurns(with: "run-error.sse")

        let last = replies(try await updates(transport.send("Please fail"))).last

        XCTAssertEqual(last?.outcome, .failed(message: "Something went wrong on Marcel's side, so this message was not answered. Try again in a moment.", code: "failed"))
        XCTAssertEqual(server.requests.count, 1, "a finished turn is not fetched again")
    }

    func testAnApprovalEndsTheTurn() async throws {
        answerTurns(with: "approval.sse")

        let last = replies(try await updates(transport.send("Mail the plumber"))).last

        XCTAssertEqual(last?.outcome, .needsApproval)
    }

    // MARK: Answering a question (MAR-10)

    func testAYesGoesToTheBackendAsTheProtocolsResumeWithNoMessage() async throws {
        answerTurns(with: "plain-reply.sse")

        let last = replies(try await updates(transport.answer("int-call_mail_1", yes: true))).last

        XCTAssertEqual(last?.outcome, .finished)
        let body = try XCTUnwrap(server.requests.first?.json)
        XCTAssertEqual((body["messages"] as? [Any])?.count, 0)
        let resume = try XCTUnwrap(body["resume"] as? [[String: Any]])
        XCTAssertEqual(resume.count, 1)
        XCTAssertEqual(resume.first?["interruptId"] as? String, "int-call_mail_1")
        XCTAssertEqual(resume.first?["status"] as? String, "resolved")
        XCTAssertEqual((resume.first?["payload"] as? [String: Any])?["approved"] as? Bool, true)
        XCTAssertNotNil(body["runId"] as? String)
    }

    func testANoSaysSo() async throws {
        answerTurns(with: "plain-reply.sse")

        _ = try await updates(transport.answer("int-call_mail_1", yes: false))

        let resume = try XCTUnwrap(server.requests.first?.json?["resume"] as? [[String: Any]])
        XCTAssertEqual((resume.first?["payload"] as? [String: Any])?["approved"] as? Bool, false)
    }

    func testAMessageCarriesNoResume() async throws {
        answerTurns(with: "plain-reply.sse")

        _ = try await updates(transport.send("Hello"))

        XCTAssertNil(server.requests.first?.json?["resume"])
    }

    /// The backend refuses a second yes, and an answer to a question answered before (MAR-200).
    func testAnAnswerTheBackendHadBeforeIsBusy() async throws {
        server.on("POST /agent", .status(409))

        let error = await failure(of: transport.answer("int-call_mail_1", yes: true))

        XCTAssertEqual(error as? TransportError, .busy)
        XCTAssertEqual(server.requests.count, 1, "never sent again by itself")
    }

    func testAnAnswerWhoseConnectionBrokeIsFollowedAgainNotSentAgain() async throws {
        answerTurns(with: "plain-reply.sse", breaks: true)
        answerCatchUp(with: "plain-reply.sse")

        let last = replies(try await updates(transport.answer("int-call_mail_1", yes: true))).last

        XCTAssertEqual(last?.outcome, .finished)
        XCTAssertEqual(server.requests.filter { $0.method == "POST" }.count, 1)
    }

    // MARK: Refusals

    // MARK: Questions for the phone (LOC-1)

    func testWhenMarcelAsksThePhoneItsAnswerIsSentAndTheReplyCarriesOn() async throws {
        let phone = FakePhone(answer: .located(place: "Gent, Belgium", latitude: 51.05, longitude: 3.72,
                                               timeZone: "Europe/Brussels"))
        transport = BackendTransport(address: address, tokens: tokens, session: server.session,
                                     retryDelays: [.zero], phone: phone)
        var turns = 0
        server.on("POST /agent") { [unowned self] request in
            turns += 1
            let runId = request.json?["runId"] as? String ?? "?"
            let name = turns == 1 ? "phone-question.sse" : "phone-answered.sse"
            return .stream(try! recorded(name, runId: runId))
        }

        let said = try await updates(transport.send("What is the weather here?"))
        let all = replies(said)

        // The chat is told while the phone answers, so the app does not let go of the turn then.
        XCTAssertEqual(said.filter { $0 == .askingThePhone }.count, 1)
        let asking = try XCTUnwrap(said.firstIndex(of: .askingThePhone))
        XCTAssertTrue(said[asking...].contains { if case .reply = $0 { true } else { false } }, "the reply carries on")
        XCTAssertEqual(phone.questions, ["phone_location"])
        // Nothing is said about the turn that asked: the backend counts the answer's turn as having seen it (PUSH-3).
        XCTAssertFalse(server.requests.contains { $0.path == "/agent/seen" })
        let posted = server.requests.filter { $0.method == "POST" && $0.path == "/agent" }
        XCTAssertEqual(posted.count, 2)
        let answer = try XCTUnwrap((posted[1].json?["messages"] as? [[String: Any]])?.first)
        XCTAssertEqual(answer["role"] as? String, "tool")
        XCTAssertEqual(answer["toolCallId"] as? String, "pyd_ai_tool_call_id__phone_location")
        XCTAssertEqual(answer["content"] as? String, phone.answer.json)
        XCTAssertFalse((answer["id"] as? String ?? "").isEmpty)
        XCTAssertNotEqual(posted[0].json?["runId"] as? String, posted[1].json?["runId"] as? String)
        let last = try XCTUnwrap(all.last)
        XCTAssertEqual(last.text, "In Gent it is 6 degrees and dry.")
        XCTAssertEqual(last.outcome, .finished)
        XCTAssertEqual(last.steps, [Reply.Step(id: "pyd_ai_tool_call_id__phone_location", name: "phone_location",
                                               done: true)])
        XCTAssertFalse(all.dropLast().contains { $0.outcome != nil }, "the member sees one turn, not two")
    }

    /// The phone can take long to answer, and its sign-in can be the next member's by then (MAR-117).
    func testAnAnswerOfThePhoneIsNotSentOnceNobodyListensAnyMore() async throws {
        let phone = SlowPhone()
        transport = BackendTransport(address: address, tokens: tokens, session: server.session,
                                     retryDelays: [.zero], phone: phone)
        answerTurns(with: "phone-question.sse")
        let stream = transport.send("Where am I?")
        let listening = Task { for try await _ in stream {} }
        await phone.isAsked()

        listening.cancel()
        _ = try? await listening.value
        try tokens.save("the-next-members-token")
        phone.answers()
        try await Task.sleep(for: .milliseconds(200))

        XCTAssertEqual(server.requests.count, 1, "only the member's own message")
    }

    // MARK: The phone's answer did not arrive (MAR-113)

    /// What the backend has stored once Marcel asked the phone something: the message, and the question after it.
    private func waitingForThePhone(_ id: String, running: Bool = false, then more: String = "") -> StubServer.Answer {
        .status(200, """
        {"messages": [
            {"id": "\(id)", "role": "user", "content": "What is the weather here?"},
            {"id": "01.0", "role": "assistant", "content": "Let me look.", "toolCalls": [
                {"id": "call-1", "type": "function", "function": {"name": "weather_sites", "arguments": "{}"}}]},
            {"id": "02.0", "role": "tool", "toolCallId": "call-1", "content": "two"},
            {"id": "03.0", "role": "assistant", "toolCalls": [{"id": "call-2", "type": "function",
                "function": {"name": "phone_calendar", "arguments": "{\\"days\\": 2}"}}]}\(more)
        ], "times": {}, "running": \(running)}
        """)
    }

    private func answering(with phone: FakePhone) -> BackendTransport {
        BackendTransport(address: address, tokens: tokens, session: server.session, retryDelays: [.zero], phone: phone)
    }

    private func messagesPosted() -> [[String: Any]] {
        server.requests.filter { $0.method == "POST" }.flatMap { $0.json?["messages"] as? [[String: Any]] ?? [] }
    }

    func testWhenThePhonesAnswerDoesNotArriveTryingAgainAsksThePhoneAgainAndMarcelGoesOn() async throws {
        let phone = FakePhone(answer: .notAllowed(to: "where this phone is"))
        transport = answering(with: phone)
        var inReach = true
        server.on("POST /agent") { [unowned self] request in
            guard inReach else { return .offline }
            // The home server goes out of reach between Marcel's question and the phone's answer.
            inReach = false
            return .stream(try! recorded("phone-question.sse", runId: request.json?["runId"] as? String ?? "?"))
        }
        server.on("GET /agent", .offline)

        let error = await failure(of: transport.send("What is the weather here?", id: "try-1", earlier: []))
        XCTAssertEqual(error as? TransportError, .unreachable)

        server.on("GET /conversation", waitingForThePhone("try-1"))
        answerTurns(with: "phone-answered.sse")
        let said = try await updates(transport.send("What is the weather here?", id: "try-2", earlier: ["try-1"]))

        let posted = messagesPosted()
        XCTAssertEqual(posted.map { $0["role"] as? String }, ["user", "tool", "tool"], "the question is asked once")
        XCTAssertEqual(posted.last?["toolCallId"] as? String, "call-2")
        XCTAssertEqual(posted.last?["content"] as? String, phone.answer.json, "the answer a refusal always gave")
        XCTAssertEqual(phone.questions, ["phone_location", "phone_calendar"], "asked afresh: nothing is kept")
        XCTAssertEqual(phone.arguments.last, #"{"days": 2}"#)
        XCTAssertEqual(said.first, .askingThePhone, "so the app does not let go of it now")
        let last = try XCTUnwrap(replies(said).last)
        XCTAssertEqual(last.outcome, .finished)
        XCTAssertEqual(last.text, "Let me look.\n\nIn Gent it is 6 degrees and dry.", "one reply, carried on")
        XCTAssertEqual(last.steps.map(\.name), ["weather_sites", "phone_calendar"])
        XCTAssertTrue(last.steps.allSatisfy(\.done))
    }

    func testAfterSeveralTriesTheOneThatArrivedIsGoneOnWithAlsoWhenThePhoneIsAskedASecondThing() async throws {
        let phone = FakePhone(answer: .unknown)
        transport = answering(with: phone)
        server.on("GET /conversation", waitingForThePhone("try-1"))
        server.on("POST /agent") { [unowned self] request in
            let name = posts() == 1 ? "phone-question.sse" : "phone-answered.sse"
            return .stream(try! recorded(name, runId: request.json?["runId"] as? String ?? "?"))
        }

        let last = replies(try await updates(transport.send("Hi", id: "try-3", earlier: ["try-0", "try-1", "try-2"]))).last

        XCTAssertEqual(messagesPosted().map { $0["role"] as? String }, ["tool", "tool"])
        XCTAssertEqual(phone.questions, ["phone_calendar", "phone_location"])
        XCTAssertEqual(last?.outcome, .finished)
        XCTAssertEqual(last?.text, "Let me look.\n\nIn Gent it is 6 degrees and dry.")
    }

    func testTwoThingsAskedOfThePhoneAtOnceAreBothAnsweredInOneTurn() async throws {
        let phone = FakePhone(answer: .unknown)
        transport = answering(with: phone)
        server.on("GET /conversation", .status(200, """
        {"messages": [
            {"id": "try-1", "role": "user", "content": "Hi"},
            {"id": "01.0", "role": "assistant", "toolCalls": [
                {"id": "c1", "type": "function", "function": {"name": "phone_location", "arguments": "{}"}},
                {"id": "c2", "type": "function", "function": {"name": "phone_calendar", "arguments": "{}"}}]}
        ], "times": {}}
        """))
        answerTurns(with: "phone-answered.sse")

        _ = try await updates(transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(messagesPosted().map { $0["toolCallId"] as? String }, ["c1", "c2"])
        XCTAssertEqual(posts(), 1)
    }

    func testAnAnswerOfThePhoneThatDidArriveIsNotPostedAgain() async {
        let phone = FakePhone(answer: .unknown)
        transport = answering(with: phone)
        server.on("GET /conversation", waitingForThePhone("try-1", then: """
        , {"id": "04.0", "role": "tool", "toolCallId": "call-2", "content": "{}"},
          {"id": "05.0", "role": "assistant", "content": "It is dry."}
        """))

        let error = await failure(of: transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(error as? TransportError, .alreadyArrived)
        XCTAssertEqual(phone.questions, [])
        XCTAssertEqual(posts(), 0)
    }

    func testWhileMarcelIsAnsweringThePhonesAnswerMayHaveArrivedSoItIsNotPosted() async {
        let phone = FakePhone(answer: .unknown)
        transport = answering(with: phone)
        server.on("GET /conversation", waitingForThePhone("try-1", running: true))

        let error = await failure(of: transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(error as? TransportError, .busy)
        XCTAssertEqual(phone.questions, [])
        XCTAssertEqual(posts(), 0)
    }

    func testAQuestionForThePhoneThatAnotherMessageAskedIsNotAnsweredForThisOne() async throws {
        let phone = FakePhone(answer: .unknown)
        transport = answering(with: phone)
        server.on("GET /conversation", waitingForThePhone("another"))
        answerTurns(with: "plain-reply.sse")

        _ = try await updates(transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(phone.questions, [])
        XCTAssertEqual(messagesPosted().map { $0["role"] as? String }, ["user"])
    }

    func testWithoutAPhoneThatAnswersAMessageThatWaitsForOneHasArrived() async {
        server.on("GET /conversation", waitingForThePhone("try-1"))

        let error = await failure(of: transport.send("Hi", id: "try-2", earlier: ["try-1"]))

        XCTAssertEqual(error as? TransportError, .alreadyArrived)
        XCTAssertEqual(posts(), 0)
    }

    func testAMessageThatWaitsForThePhoneIsNotOneTheBackendIsDoneWith() async throws {
        server.on("GET /conversation", waitingForThePhone("try-1"))

        let there = try await transport.has(["try-1"])

        XCTAssertEqual(there, [])
    }

    func testWithoutAPhoneThatAnswersTheTurnEndsWithTheQuestion() async throws {
        answerTurns(with: "phone-question.sse")

        let said = try await updates(transport.send("What is the weather here?"))
        let all = replies(said)

        XCTAssertFalse(said.contains(.askingThePhone), "nothing answers the phone's question here")
        XCTAssertEqual(server.requests.filter { $0.method == "POST" }.count, 1)
        XCTAssertEqual(all.last?.outcome, .finished)
    }

    func testAPhoneTheBackendNoLongerKnowsIsSignedOut() async {
        server.on("POST /agent", .status(401, #"{"detail":"unknown or missing app token"}"#))

        let error = await failure(of: transport.send("Hi"))

        XCTAssertEqual(error as? TransportError, .signedOut)
    }

    func testASecondMessageWhileMarcelIsAnsweringIsBusy() async {
        server.on("POST /agent", .status(409, #"{"detail":"Marcel is still answering your last message"}"#))

        let error = await failure(of: transport.send("Hi"))

        XCTAssertEqual(error as? TransportError, .busy)
        XCTAssertEqual(server.requests.count, 1, "busy is the caller's to handle")
    }

    func testAnUnexpectedStatusIsRefusedWithItsNumber() async {
        server.on("POST /agent", .status(500, "oops"))

        let error = await failure(of: transport.send("Hi"))

        XCTAssertEqual(error as? TransportError, .refused(500))
    }

    func testWithoutATokenNothingIsAsked() async {
        try? tokens.delete()

        let error = await failure(of: transport.send("Hi"))

        XCTAssertEqual(error as? TransportError, .signedOut)
        XCTAssertTrue(server.requests.isEmpty)
    }

    // MARK: A Keychain that cannot be read (MAR-205)

    func testAKeychainThatCannotBeReadIsNotSignedOutAndAsksNothing() async {
        let transport = BackendTransport(address: address, tokens: UnreadableTokens(), session: server.session,
                                         retryDelays: [.zero])

        let sending = await failure(of: transport.send("Hi"))
        var loading: Error?
        do { _ = try await transport.conversation() } catch { loading = error }

        XCTAssertEqual(sending as? TransportError, .tokenUnreadable)
        XCTAssertEqual(loading as? TransportError, .tokenUnreadable)
        XCTAssertEqual(TransportError.tokenUnreadable.passes, true, "tried again later, as out of reach")
        XCTAssertTrue(server.requests.isEmpty)
    }

    // MARK: The tunnel's error pages (MAR-205)

    func testTheTunnelsErrorPagesMidAnswerAreOutOfReachAndTheWholeAnswerArrivesOnce() async throws {
        answerTurns(with: "cut-mid-reply.sse", breaks: true)
        var tries = 0
        server.on("GET /agent") { [unowned self] _ in
            tries += 1
            switch tries {
            case 1: return .tunnel(530)
            case 2: return .tunnel(502)
            case 3: return .tunnel(503)
            default:
                let runId = server.requests.first?.json?["runId"] as? String ?? "?"
                return .stream(try! recorded("replay.sse", runId: runId))
            }
        }
        let transport = BackendTransport(address: address, tokens: tokens, session: server.session,
                                         retryDelays: Array(repeating: .zero, count: 5))

        let all = try await updates(transport.send("Count slowly"))

        XCTAssertEqual(tries, 4)
        XCTAssertEqual(all.filter { $0 == .reconnecting }.count, 4)
        let last = try XCTUnwrap(replies(all).last)
        XCTAssertEqual(last.text, "One, two, three, four, five, done.")
        XCTAssertEqual(last.outcome, .finished)
        XCTAssertEqual(server.requests.filter { $0.method == "POST" }.count, 1, "sent once")
    }

    func testAMessageThatMeetsTheTunnelsErrorPageIsLookedForAndNotRefused() async throws {
        server.on("POST /agent", .tunnel(530))
        answerCatchUp(with: "replay.sse")

        let all = try await updates(transport.send("Count slowly"))

        XCTAssertEqual(replies(all).last?.text, "One, two, three, four, five, done.")
        XCTAssertEqual(server.requests.map { "\($0.method) \($0.path)" }, ["POST /agent", "GET /agent"])
    }

    func testTheTunnelsErrorPagesWhileLoadingAreOutOfReach() async {
        for status in [502, 503, 504, 520, 522, 524, 530] {
            server.on("GET /conversation", .tunnel(status))
            var error: Error?
            do { _ = try await transport.conversation() } catch let thrown { error = thrown }
            XCTAssertEqual(error as? TransportError, .unreachable, "\(status)")
        }
    }

    func testMarcelAgentsOwn503KeepsItsMeaning() async {
        server.on("POST /agent", .json(503, #"{"detail":"Marcel cannot keep track of messages right now"}"#))

        let error = await failure(of: transport.send("Hi"))

        XCTAssertEqual(error as? TransportError, .refused(503))
        XCTAssertEqual(server.requests.count, 1, "not looked for: it was not taken")
    }

    func testTheTunnelGivingUpForGoodIsOutOfReachWithNoNumber() async {
        server.on("POST /agent", .tunnel(530))
        server.on("GET /agent", .tunnel(530))

        let error = await failure(of: transport.send("Hi"))

        XCTAssertEqual(error as? TransportError, .unreachable)
        XCTAssertFalse((error as? TransportError)?.sentence(assistant: "Marcel").contains("530") ?? true)
    }

    // MARK: A dropped connection

    func testAStreamCutMidReplyIsCaughtUpWithGetAgentAndReplacedByTheWholeTurn() async throws {
        answerTurns(with: "cut-mid-reply.sse", breaks: true)
        answerCatchUp(with: "replay.sse")

        let all = try await updates(transport.send("Count slowly"))

        XCTAssertEqual(server.requests.map { "\($0.method) \($0.path)" }, ["POST /agent", "GET /agent"])
        XCTAssertEqual(server.requests[1].headers["Authorization"], "Bearer the-app-token")
        let reconnect = try XCTUnwrap(all.firstIndex(of: .reconnecting))
        let before = replies(Array(all[..<reconnect])), after = replies(Array(all[reconnect...]))
        XCTAssertEqual(before.last?.text, "One, two, three, ")
        // The replay starts from the turn's first event: a fresh reply, not added to the partial one.
        XCTAssertEqual(after.first?.text, "")
        XCTAssertEqual(after.last?.text, "One, two, three, four, five, done.")
        XCTAssertEqual(after.last?.outcome, .finished)
    }

    func testACatchUpThatBreaksTooIsTriedAgain() async throws {
        answerTurns(with: "cut-mid-reply.sse", breaks: true)
        var tries = 0
        server.on("GET /agent") { [unowned self] _ in
            tries += 1
            let runId = server.requests.first?.json?["runId"] as? String ?? "?"
            return .stream(try! recorded(tries == 1 ? "cut-mid-reply.sse" : "replay.sse", runId: runId),
                           breaks: tries == 1)
        }

        let last = replies(try await updates(transport.send("Count slowly"))).last

        XCTAssertEqual(tries, 2)
        XCTAssertEqual(last?.outcome, .finished)
    }

    func testAMessageWhoseAnswerNeverArrivedIsCaughtUpToo() async throws {
        // The message reached the backend, but the connection failed before the answer began.
        var posted: String?
        server.on("POST /agent") { request in
            posted = request.json?["runId"] as? String
            return .offline
        }
        server.on("GET /agent") { [unowned self] _ in .stream(try! recorded("plain-reply.sse", runId: posted ?? "?")) }

        let last = replies(try await updates(transport.send("Hello"))).last

        XCTAssertEqual(last?.outcome, .finished)
    }

    func testWhenTheLatestTurnIsAnEarlierOneTheMessageDidNotArrive() async {
        server.on("POST /agent", .offline)
        server.on("GET /agent") { [unowned self] _ in .stream(try! recorded("plain-reply.sse", runId: "an-earlier-turn")) }

        let error = await failure(of: transport.send("Hello"))

        XCTAssertEqual(error as? TransportError, .notDelivered)
    }

    func testWhenTheBackendHasNoTurnAnyMoreTheAnswerIsLost() async {
        // A restart of marcel-agent forgets the latest turn.
        answerTurns(with: "cut-mid-reply.sse", breaks: true)
        server.on("GET /agent", .status(204))

        let error = await failure(of: transport.send("Count slowly"))

        XCTAssertEqual(error as? TransportError, .lost)
    }

    func testWhenTheBackendStaysOutOfReachItGivesUpAfterItsTries() async throws {
        answerTurns(with: "cut-mid-reply.sse", breaks: true)
        server.on("GET /agent", .offline)

        var all: [TurnUpdate] = []
        var failure: Error?
        do { for try await update in transport.send("Count slowly") { all.append(update) } } catch { failure = error }

        XCTAssertEqual(failure as? TransportError, .unreachable)
        XCTAssertEqual(all.filter { $0 == .reconnecting }.count, 3, "one try per delay")
        XCTAssertEqual(server.requests.filter { $0.method == "GET" }.count, 3)
    }

    func testSignedOutWhileCatchingUpIsSignedOut() async {
        answerTurns(with: "cut-mid-reply.sse", breaks: true)
        server.on("GET /agent", .status(401))

        let error = await failure(of: transport.send("Count slowly"))

        XCTAssertEqual(error as? TransportError, .signedOut)
    }

    // MARK: Following the latest turn

    func testFollowingReplaysTheLatestTurn() async throws {
        server.on("GET /agent", .stream(try recorded("tool-step.sse", runId: "whatever")))

        let last = replies(try await updates(transport.follow())).last

        XCTAssertEqual(last?.text, "It is sunny in Ghent, 12 degrees.")
        XCTAssertEqual(server.requests.first?.headers["Authorization"], "Bearer the-app-token")
    }

    func testFollowingWhenThereIsNoTurnEndsAtOnce() async throws {
        server.on("GET /agent", .status(204))

        let all = try await updates(transport.follow())

        XCTAssertTrue(all.isEmpty)
    }

    /// MAR-112: a reply that ended is followed once; only a broken one is asked for again.
    func testAFollowedReplyThatEndsIsReadOnceWithGetAgent() async throws {
        server.on("GET /agent", .stream(try recorded("tool-step.sse", runId: "whatever")))

        _ = try await updates(transport.follow())

        XCTAssertEqual(server.requests.filter { $0.method == "GET" }.count, 1)
    }

    func testAFollowedReplyThatBreaksHalfwayIsAskedForAgain() async throws {
        var tries = 0
        server.on("GET /agent") { [unowned self] _ in
            tries += 1
            return .stream(try! recorded(tries == 1 ? "cut-mid-reply.sse" : "replay.sse", runId: "whatever"),
                           breaks: tries == 1)
        }

        let last = replies(try await updates(transport.follow())).last

        XCTAssertEqual(tries, 2)
        XCTAssertEqual(last?.outcome, .finished)
    }

    // MARK: The conversation so far

    func testTheConversationIsLoadedWithTheTokenAndMapped() async throws {
        let recorded = try String(contentsOf: ReplyTests.fixtures.appending(path: "conversation.json"), encoding: .utf8)
        server.on("GET /conversation", .status(200, recorded))

        let loaded = try await transport.conversation()

        XCTAssertEqual(loaded.messages.count, 8)
        XCTAssertEqual(loaded.messages.first?.text, "Hello Marcel")
        XCTAssertFalse(loaded.running)
        let request = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(request.query, "limit=50")
        XCTAssertEqual(request.headers["Authorization"], "Bearer the-app-token")
    }

    func testAnOlderPageIsAskedBeforeTheCursorOfTheOneShown() async throws {
        // MAR-107: the newest page says where the older messages begin; the next page is asked from there.
        server.on("GET /conversation", .status(200, #"{"messages": [{"id": "n1", "role": "user", "content": "Newest"}], "times": {}, "running": false, "older": "cursor-1"}"#))
        let newest = try await transport.conversation()
        XCTAssertEqual(newest.older, "cursor-1")

        server.on("GET /conversation", .status(200, #"{"messages": [{"id": "o1", "role": "user", "content": "Oldest"}], "times": {}, "older": null}"#))
        let older = try await transport.earlier(before: "cursor-1")

        XCTAssertEqual(server.requests.last?.query, "limit=50&before=cursor-1")
        XCTAssertEqual(older.messages.map(\.text), ["Oldest"])
        XCTAssertNil(older.older, "nothing before the very first message")
    }

    func testLoadingTheConversationSignedOutOrOfflineSaysSo() async {
        server.on("GET /conversation", .status(401))
        do {
            _ = try await transport.conversation()
            XCTFail("should be signed out")
        } catch {
            XCTAssertEqual(error as? TransportError, .signedOut)
        }

        server.on("GET /conversation", .offline)
        do {
            _ = try await transport.conversation()
            XCTFail("should be out of reach")
        } catch {
            XCTAssertEqual(error as? TransportError, .unreachable)
        }
    }

    func testABackendBelowAPathIsAskedBelowThatPath() async throws {
        transport = BackendTransport(address: URL(string: "https://example.org/marcel")!, tokens: tokens,
                                     session: server.session, retryDelays: [])
        server.on("GET /marcel/conversation", .status(200, #"{"messages": [], "times": {}}"#))

        let loaded = try await transport.conversation()

        XCTAssertEqual(loaded.messages, [])
    }

    func testTheBackendsSignOfLifeDuringALongSilenceIsSkipped() async throws {
        // marcel-agent sends ": still working" every 15 seconds while a tool runs.
        let lines = try recorded("tool-step.sse", runId: "r").components(separatedBy: "\n")
        let withSigns = lines.flatMap { $0.contains("TOOL_CALL_END") ? [$0, "", ": still working", ""] : [$0] }
        server.on("POST /agent") { request in
            let runId = request.json?["runId"] as? String ?? "?"
            return .stream(withSigns.joined(separator: "\n").replacingOccurrences(of: #""runId":"r""#,
                                                                                with: "\"runId\":\"\(runId)\""))
        }

        let last = replies(try await updates(transport.send("Weather?"))).last

        XCTAssertEqual(last?.text, "It is sunny in Ghent, 12 degrees.")
        XCTAssertEqual(last?.outcome, .finished)
        XCTAssertEqual(server.requests.count, 1, "no reconnect")
    }

    func testAfter45SecondsWithoutAnyLineTheTurnIsFetchedAgain() {
        // The backend's sign of life comes every 15 seconds, so 45 seconds of nothing is a dead line.
        XCTAssertEqual(BackendTransport.quietLimit, 45)
    }
}
