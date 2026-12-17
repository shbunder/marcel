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
    private var failure: AssistantError?
    private var holding = false
    private var waiting: [CheckedContinuation<Void, Never>] = []

    init(_ assistant: Assistant = .marcel) { now = assistant }

    var asked: [AssistantChange] { lock.withLock { log } }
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
}

/// "Create your Marcel" and the same three choices in Settings (AVATAR-3).
@MainActor
final class YourMarcelTests: XCTestCase {
    private let frog = AvatarLook(code: "frog-00k8-0jeq")!
    private var client: HandAssistant!
    private var saved: [Assistant] = []

    private func model(_ assistant: Assistant = .marcel) -> YourMarcelModel {
        client = HandAssistant(assistant)
        saved = []
        return YourMarcelModel(assistant: assistant, client: client) { [weak self] in self?.saved.append($0) }
    }

    // MARK: Picking an avatar

    func testItStartsFromTheMembersOwnAvatarOrThePinkGiraffe() {
        XCTAssertEqual(model().avatar, .pinkGiraffe)
        XCTAssertEqual(model(Assistant(name: "Juno", avatar: frog.code)).avatar, frog)
        XCTAssertEqual(model(Assistant(name: "Juno", avatar: "unicorn-0000-0000")).avatar, .pinkGiraffe,
                       "an animal this version cannot draw")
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

    /// Two codes can be the same animal in the same colours: to a person that is the same avatar.
    func testTheFourLookDifferent() {
        let model = model()
        model.keep(.animal)
        for _ in 0..<200 {
            model.shuffle()
            XCTAssertEqual(Set((model.others + [model.avatar]).map { [$0.main, $0.second] }).count, 4)
        }
    }

    func testThereAreThreeOthersFromTheStart() {
        XCTAssertEqual(Set(model().others + [.pinkGiraffe]).count, 4)
    }

    func testKeepingTheAnimalChangesOnlyTheColours() {
        let model = model(Assistant(name: "Juno", avatar: frog.code))
        model.keep(.animal)
        for _ in 0..<30 {
            let before = model.avatar
            model.shuffle()
            XCTAssertEqual(Set((model.others + [model.avatar]).map(\.species)), [.frog])
            XCTAssertNotEqual([model.avatar.main, model.avatar.second], [before.main, before.second])
        }
    }

    func testKeepingTheColoursChangesOnlyTheAnimal() {
        let model = model(Assistant(name: "Juno", avatar: frog.code))
        model.keep(.colours)
        for _ in 0..<30 {
            let before = model.avatar
            model.shuffle()
            XCTAssertEqual(Set((model.others + [model.avatar]).map(\.main)), [frog.main])
            XCTAssertNotEqual(model.avatar.species, before.species)
            XCTAssertFalse(model.others.contains { $0.species == model.avatar.species })
        }
    }

    /// Keeping both would leave nothing to shuffle, so the second takes over from the first.
    func testOneThingIsKeptAtATimeAndTappingItAgainLetsGo() {
        let model = model()
        XCTAssertNil(model.kept)
        model.keep(.animal)
        XCTAssertEqual(model.kept, .animal)
        model.keep(.colours)
        XCTAssertEqual(model.kept, .colours)
        model.keep(.colours)
        XCTAssertNil(model.kept)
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

    /// Whoever keeps the giraffe has chosen it too: the server knows it, and nobody is asked again.
    func testKeepingThePinkGiraffeIsSavedAsAChoice() async {
        let went = await model().save(.avatar)
        XCTAssertTrue(went)
        XCTAssertEqual(client.asked, [AssistantChange(avatar: "giraffe-00k8-0jeq")])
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
        model.keep(.animal)
        let second = await model.save(.avatar)

        XCTAssertFalse(second)
        XCTAssertEqual(model.avatar, picked)
        XCTAssertEqual(model.others, others)
        XCTAssertNil(model.kept)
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
        model.keep(.animal)
        model.name = "Pip"
        model.tone = .plain

        model.startOver()

        XCTAssertNil(model.problem, "an old problem is not shown on the next page")
        XCTAssertEqual(model.avatar, frog)
        XCTAssertNil(model.kept)
        XCTAssertEqual(model.name, "Juno")
        XCTAssertEqual(model.tone, .warm)
    }

    func testANewAssistantFromTheServerIsShownUnlessTheMemberIsChoosing() {
        let model = model()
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
        XCTAssertEqual(saved.last, Assistant(name: "Juno", tone: "warm", avatar: "giraffe-00k8-0jeq"))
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
        let rows = SettingsRow.rows(Assistant(name: "Juno", tone: "warm", avatar: "frog-00k8-0jeq"))
        XCTAssertEqual(rows.map(\.title), ["Avatar", "Name", "Tone"])
        XCTAssertEqual(rows.map(\.value), ["Pink frog", "Juno", "Warm"])
        XCTAssertEqual(SettingsRow.rows(.marcel).map(\.value), ["Pink giraffe", "Marcel", "Plain"])
        XCTAssertEqual(rows.map(\.part), [.avatar, .name, .tone])
    }

    // MARK: Everywhere else

    func testTheScreensTakeTheAvatarsColours() {
        XCTAssertEqual(MemberLook(.pinkGiraffe), .pinkGiraffe)
        let blue = AvatarLook(code: "duck-0000-0001")!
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
