import AvatarKit
import Foundation
import MarcelCore
import PixelKit
import XCTest

@testable import MarcelChat

/// An assistant client the test drives: it answers as told, and remembers what was asked.
final class HandAssistant: AssistantClient, @unchecked Sendable {
    private let lock = NSLock()
    private var now: Assistant
    private var log: [AssistantChange] = []
    private var introductions = 0
    private var introductionFails: AssistantError?
    private var failure: AssistantError?
    private var holding = false
    private var waiting: [CheckedContinuation<Void, Never>] = []

    init(_ assistant: Assistant = .marcel) { now = assistant }

    var asked: [AssistantChange] { lock.withLock { log } }
    /// How often the assistant was asked to introduce itself.
    var introduced: Int { lock.withLock { introductions } }
    func introductionFails(_ error: AssistantError?) { lock.withLock { introductionFails = error } }
    /// Answers nothing until `release()`, as on a slow connection.
    func hold() { lock.withLock { holding = true } }
    func release() {
        for one in lock.withLock({ holding = false; defer { waiting = [] }; return waiting }) { one.resume() }
    }
    func fails(_ error: AssistantError?) { lock.withLock { failure = error } }

    func change(_ change: AssistantChange) async throws -> Assistant {
        lock.withLock { log.append(change) }
        await withCheckedContinuation { one in
            let goesOn = lock.withLock { if holding { waiting.append(one) }; return !holding }
            if goesOn { one.resume() }
        }
        return try lock.withLock {
            if let failure { throw failure }
            now = Assistant(name: change.name?.trimmingCharacters(in: .whitespaces) ?? now.name,
                            tone: change.tone ?? now.tone, avatar: change.avatar ?? now.avatar)
            return now
        }
    }

    func introduce() async throws {
        try lock.withLock {
            introductions += 1
            if let introductionFails { throw introductionFails }
        }
    }
}

/// "Create your Marcel" and the same three choices in Settings (AVATAR-3).
@MainActor
final class YourMarcelTests: XCTestCase {
    private let frog = AvatarLook(code: "frog")!
    private var client: HandAssistant!
    private var saved: [Assistant] = []

    private func model(_ assistant: Assistant = .marcel) -> YourMarcelModel {
        client = HandAssistant(assistant)
        saved = []
        return YourMarcelModel(assistant: assistant, client: client) { [weak self] in self?.saved.append($0) }
    }

    // MARK: Picking an avatar

    /// A member with no avatar starts on one of the fifteen, never on the stand-in (which cannot be saved).
    func testItStartsFromTheMembersOwnAvatarOrOneOfTheFifteen() {
        XCTAssertTrue(AvatarLook.readyMade.joined().contains(model().avatar))
        XCTAssertFalse(model().avatar.isStandIn)
        XCTAssertEqual(model(Assistant(name: "Juno", avatar: frog.code)).avatar, frog)
        let unknown = model(Assistant(name: "Juno", avatar: "dragon"))
        XCTAssertFalse(unknown.avatar.isStandIn)
        XCTAssertTrue(AvatarLook.readyMade.joined().contains(unknown.avatar), "a code this version cannot draw")
    }

    func testAShuffleGivesAnotherAvatarAndThreeOthersToTake() {
        let model = model()
        for _ in 0..<50 {
            let before = model.avatar
            model.shuffle()
            XCTAssertNotEqual(model.avatar, before)
            XCTAssertEqual(model.others.count, 3)
            XCTAssertEqual(Set(model.others + [model.avatar]).count, 4, "all different")
        }
    }

    /// Each recipe has its own colours, so four different codes are four different looks.
    func testTheFourLookDifferent() {
        let model = model()
        for _ in 0..<200 {
            model.shuffle()
            XCTAssertEqual(Set((model.others + [model.avatar]).map(\.code)).count, 4)
        }
    }

    func testThereAreThreeOthersFromTheStart() {
        let model = model()
        XCTAssertEqual(model.others.count, 3)
        XCTAssertEqual(Set(model.others + [model.avatar]).count, 4)
    }

    /// A shuffle picks another of the fifteen, and never the stand-in.
    func testTheShuffleOnlyPicksFromTheFifteen() {
        let model = model()
        let fifteen = Set(AvatarLook.readyMade.joined().map(\.code))
        for _ in 0..<100 {
            model.shuffle()
            XCTAssertTrue(fifteen.contains(model.avatar.code))
            XCTAssertTrue(model.others.allSatisfy { fifteen.contains($0.code) })
        }
    }

    /// The one you had takes its place, so you can go back to it.
    func testTakingOneOfTheOthersSwapsThem() {
        let model = model()
        model.shuffle()
        let (had, others) = (model.avatar, model.others)

        model.take(others[1])

        XCTAssertEqual(model.avatar, others[1])
        XCTAssertEqual(model.others, [others[0], had, others[2]])
    }

    // MARK: Saving

    func testSavingTheAvatarSendsOnlyItsCodeAndTellsTheApp() async {
        let model = model(Assistant(name: "Juno", tone: "warm"))
        model.take(model.others[0])

        let went = await model.save(.avatar)

        XCTAssertTrue(went)
        XCTAssertEqual(client.asked, [AssistantChange(avatar: model.avatar.code)])
        XCTAssertEqual(saved, [Assistant(name: "Juno", tone: "warm", avatar: model.avatar.code)])
        XCTAssertEqual(model.assistant, saved.last)
    }

    /// Saving the avatar on screen sends its code, the animal's name, and nothing else.
    func testSavingTheStartingAvatarSendsItsCode() async {
        let model = model()
        let shown = model.avatar
        let went = await model.save(.avatar)
        XCTAssertTrue(went)
        XCTAssertEqual(client.asked, [AssistantChange(avatar: shown.code)])
    }

    func testWhatDidNotChangeIsNotSent() async {
        let model = model(Assistant(name: "Juno", tone: "warm", avatar: frog.code))
        for part in [YourMarcelModel.Part.avatar, .name, .tone] {
            let went = await model.save(part)
            XCTAssertTrue(went)
        }
        XCTAssertEqual(client.asked, [])
        XCTAssertEqual(saved, [])
    }

    func testTheNameAndTheToneAreSavedOnTheirOwn() async {
        let model = model()
        model.name = "  Juno "
        _ = await model.save(.name)
        model.tone = .playful
        _ = await model.save(.tone)

        XCTAssertEqual(client.asked, [AssistantChange(name: "Juno"), AssistantChange(tone: "playful")])
        XCTAssertEqual(saved.last, Assistant(name: "Juno", tone: "playful"))
        XCTAssertEqual(model.name, "Juno")
    }

    func testAnEmptyNameCannotBeSaved() {
        let model = model()
        for (name, can) in [("", false), ("   ", false), ("Juno", true), (String(repeating: "a", count: 30), true),
                            (String(repeating: "a", count: 31), false)] {
            model.name = name
            XCTAssertEqual(model.canSaveName, can, "'\(name)'")
            XCTAssertEqual(model.nameLine, name.count > 30 ? "At most 30 letters." : nil)
        }
    }

    func testAFailedSaveSaysWhyAndKeepsTheChoice() async {
        let model = model()
        model.name = "Juno"
        client.fails(.outOfReach)

        let went = await model.save(.name)

        XCTAssertFalse(went)
        XCTAssertEqual(model.problem, "Your family's Marcel at home is out of reach. Try again in a moment.")
        XCTAssertEqual(model.name, "Juno")
        XCTAssertEqual(model.assistant, .marcel)
        XCTAssertEqual(saved, [])
        XCTAssertFalse(model.saving)

        client.fails(nil)
        let again = await model.save(.name)
        XCTAssertTrue(again)
        XCTAssertNil(model.problem)
    }

    /// On a slow connection: what is being saved is what stays on screen, and a second tap saves nothing twice.
    func testWhileItSavesNothingElseChanges() async {
        let model = model()
        client.hold()
        let picked = model.others[0]
        model.take(picked)
        let others = model.others
        let first = Task { await model.save(.avatar) }
        await until { self.client.asked.count == 1 }
        XCTAssertTrue(model.saving)

        model.shuffle()
        model.take(others[1])
        let second = await model.save(.avatar)

        XCTAssertFalse(second)
        XCTAssertEqual(model.avatar, picked)
        XCTAssertEqual(model.others, others)
        client.release()
        let went = await first.value
        XCTAssertTrue(went)
        XCTAssertEqual(client.asked.count, 1)
        XCTAssertFalse(model.saving)
    }

    private func until(_ done: () -> Bool) async {
        for _ in 0..<2000 where !done() { try? await Task.sleep(for: .milliseconds(1)) }
    }

    func testAPhoneTheServerNoLongerKnowsSignsOut() async {
        let model = model()
        client.fails(.signedOut)
        let went = await model.save(.avatar)
        XCTAssertFalse(went)
        XCTAssertTrue(model.signedOut)
    }

    /// Leaving a screen in Settings without saving: the next time it opens it shows what is saved.
    func testStartingOverShowsWhatIsSaved() async {
        let model = model(Assistant(name: "Juno", tone: "warm", avatar: frog.code))
        client.fails(.outOfReach)
        model.tone = .playful
        _ = await model.save(.tone)
        XCTAssertNotNil(model.problem)
        model.shuffle()
        model.name = "Pip"
        model.tone = .plain

        model.startOver()

        XCTAssertNil(model.problem, "an old problem is not shown on the next page")
        XCTAssertEqual(model.avatar, frog)
        XCTAssertEqual(model.name, "Juno")
        XCTAssertEqual(model.tone, .warm)
    }

    func testANewAssistantFromTheServerIsShownUnlessTheMemberIsChoosing() {
        let model = model(Assistant(name: "Juno", tone: "warm", avatar: "duck"))
        model.heard(Assistant(name: "Juno", tone: "warm", avatar: frog.code))
        XCTAssertEqual(model.name, "Juno")
        XCTAssertEqual(model.avatar, frog)

        model.name = "Pi"
        model.heard(Assistant(name: "Max", tone: "warm", avatar: frog.code))
        XCTAssertEqual(model.name, "Pi", "what is being typed stays")
        XCTAssertEqual(model.assistant.name, "Max")
    }

    // MARK: Creating

    func testCreatingGoesAvatarNameToneAndThenItIsDone() async {
        let model = model()
        let create = CreateMarcel(model: model)
        XCTAssertEqual(create.part, .avatar)
        XCTAssertEqual(create.stepLabel, "Step 1 of 3")

        await create.next()
        XCTAssertEqual(create.part, .name)
        XCTAssertEqual(create.stepLabel, "Step 2 of 3")
        model.name = "Juno"
        await create.next()
        XCTAssertEqual(create.part, .tone)
        XCTAssertEqual(create.stepLabel, "Step 3 of 3")
        XCTAssertFalse(create.done)
        model.tone = .warm
        await create.next()

        XCTAssertTrue(create.done)
        XCTAssertEqual(saved.last, Assistant(name: "Juno", tone: "warm", avatar: model.avatar.code))
        XCTAssertEqual(client.introduced, 1, "the conversation opens on the assistant's introduction (MAR-6)")
        XCTAssertTrue(AvatarLook.readyMade.joined().contains(model.avatar), "starts on one of the fifteen, never the stand-in")
    }

    /// The introduction is asked for only once the last step is saved, and not by the steps before it (MAR-6).
    func testOnlyTheLastStepAsksForTheIntroduction() async {
        let create = CreateMarcel(model: model())
        await create.next()
        await create.next()
        XCTAssertEqual(client.introduced, 0)
        create.model.tone = .warm
        client.fails(.outOfReach)
        await create.next()
        XCTAssertEqual(client.introduced, 0, "not while the tone is not saved")
        XCTAssertFalse(create.done)
    }

    /// The introduction is a welcome, not a step: when it does not come, the conversation opens all the same.
    func testAnIntroductionThatDoesNotComeDoesNotKeepTheMemberFromTheirConversation() async {
        let create = CreateMarcel(model: model())
        client.introductionFails(.outOfReach)
        for _ in 0..<3 { await create.next() }
        XCTAssertTrue(create.done)
        XCTAssertNil(create.model.problem)
        XCTAssertFalse(create.model.signedOut)
    }

    func testAPhoneTheServerNoLongerKnowsSignsOutWhenItAsksForTheIntroduction() async {
        let create = CreateMarcel(model: model())
        client.introductionFails(.signedOut)
        for _ in 0..<3 { await create.next() }
        XCTAssertTrue(create.model.signedOut)
    }

    func testGoingBackAStepKeepsWhatWasChosen() async {
        let create = CreateMarcel(model: model())
        XCTAssertFalse(create.canGoBack)
        await create.next()
        XCTAssertTrue(create.canGoBack)
        create.model.name = "Juno"
        create.back()
        XCTAssertEqual(create.part, .avatar)
        create.model.take(create.model.others[0])
        let picked = create.model.avatar
        await create.next()
        XCTAssertEqual(create.part, .name)
        XCTAssertEqual(create.model.name, "Juno")
        XCTAssertEqual(create.model.avatar, picked)
    }

    /// On a slow connection a second tap must not skip a step, nor "Back" be undone when the answer comes.
    func testTappingOnWhileAStepIsSavedDoesNothing() async {
        let create = CreateMarcel(model: model())
        await create.next()
        create.model.name = "Juno"
        client.hold()
        let first = Task { await create.next() }
        await until { self.client.asked.count == 2 }

        await create.next()
        create.back()
        XCTAssertEqual(create.part, .name)

        client.release()
        await first.value
        XCTAssertEqual(create.part, .tone)
    }

    /// A server that cannot save must not keep the member from their conversation.
    func testWhenAStepCannotBeSavedTheMemberCanDoItLater() async {
        let create = CreateMarcel(model: model())
        XCTAssertFalse(create.canDoItLater)
        client.fails(.unexpected(404))

        await create.next()

        XCTAssertEqual(create.part, .avatar, "it stays on the step")
        XCTAssertTrue(create.canDoItLater)
        create.later()
        XCTAssertTrue(create.done)
    }

    /// Only a phone just paired by a member who never picked an avatar is asked.
    func testWhoIsAskedToCreateTheirMarcel() {
        XCTAssertTrue(CreateMarcel.isFor(.marcel))
        XCTAssertFalse(CreateMarcel.isFor(Assistant(name: "Marcel", avatar: frog.code)), "a second phone")
        XCTAssertFalse(CreateMarcel.isFor(nil), "an older server that does not say")
    }

    // MARK: The words

    func testEveryToneHasItsWordsAndAnExample() {
        XCTAssertEqual(Tone.allCases.map(\.rawValue), ["plain", "warm", "playful"])
        XCTAssertEqual(Tone.allCases.map(\.title), ["Plain", "Warm", "Playful"])
        XCTAssertEqual(Set(Tone.allCases.map(\.about)).count, 3)
        XCTAssertEqual(Set(Tone.allCases.map(\.example)).count, 3)
    }

    func testTheToneQuestionUsesTheNameJustGiven() {
        let model = model()
        model.name = "Juno"
        XCTAssertEqual(YourMarcelModel.Part.tone.title(model), "How should Juno talk?")
        XCTAssertEqual(YourMarcelModel.Part.avatar.title(model), "Who is your Marcel?")
        XCTAssertEqual(YourMarcelModel.Part.name.title(model), "What do you call it?")
    }

    func testTheSettingsRows() {
        let rows = SettingsRow.rows(Assistant(name: "Juno", tone: "warm", avatar: "frog"))
        XCTAssertEqual(rows.map(\.title), ["Avatar", "Name", "Tone"])
        XCTAssertEqual(rows.map(\.value), ["Frog", "Juno", "Warm"])
        XCTAssertEqual(SettingsRow.rows(Assistant(name: "Marcel", avatar: "giraffe")).map(\.value), ["Giraffe", "Marcel", "Plain"])
        XCTAssertEqual(rows.map(\.part), [.avatar, .name, .tone])
    }

    /// Settings shows how to put your Marcel on the Home Screen (APP-WIDGET).
    func testSettingsHasARowForTheHomeScreenWidget() {
        let row = WidgetHowTo.row(Assistant(name: "Juno", avatar: "frog"))
        XCTAssertEqual(row.title, "Home Screen widget")
        XCTAssertEqual(row.line, "Ask Juno from your Home Screen")
        XCTAssertTrue(row.opens)
        XCTAssertEqual(WidgetHowTo.steps.count, 3)
        XCTAssertTrue(WidgetHowTo.steps[2].contains("Ask your Marcel"), "the name the widget has in the gallery")
        XCTAssertTrue(WidgetHowTo.after(Assistant(name: "Juno")).contains("Juno's name or avatar"))
    }

    // MARK: Everywhere else

    func testTheScreensTakeTheAvatarsColours() {
        XCTAssertEqual(MemberLook(AvatarLook.standIn), .standIn)
        let blue = AvatarLook(code: "duck")!
        XCTAssertEqual(MemberLook(blue).main, PixelColor(UInt32(blue.main.hex.dropFirst(), radix: 16)!))
        XCTAssertEqual(MemberLook(blue).second, PixelColor(UInt32(blue.second.hex.dropFirst(), radix: 16)!))
    }

    func testTheConversationKeepsANewAssistantAndRemembersItForTheNextStart() async {
        var remembered: [Assistant] = []
        let transport = HandTransport()
        let chat = ChatModel(transport: transport, assistant: .marcel, remember: { remembered.append($0) })
        let juno = Assistant(name: "Juno", tone: "warm", avatar: frog.code)

        chat.take(juno)
        XCTAssertEqual(chat.assistant, juno)
        XCTAssertEqual(chat.placeholder, "Message Juno…")
        XCTAssertEqual(remembered, [juno])

        let pip = Assistant(name: "Pip", avatar: "duck-0000-0001")
        transport.conversationIs([], assistant: pip)
        await chat.reload()
        XCTAssertEqual(chat.assistant, pip, "changed on another phone")
    }
}
