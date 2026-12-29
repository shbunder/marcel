import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// What VoiceOver reads on "Create your Marcel" and on the conversation's avatar (APP-A11Y-1).
@MainActor
final class VoiceOverTests: XCTestCase {
    private let plain = "Plain. Short and to the point. For example: Rain from three. Take an umbrella."
    private let warm = "Warm. Friendly, with a few more words. For example: It will rain from three, so maybe take an "
        + "umbrella for the way home."
    private let playful = "Playful. Light, with a wink. For example: Rain from three. Your umbrella has been waiting "
        + "for this."

    /// Step 3 of "Create your Marcel", with `tone` chosen.
    private func toneStep(_ tone: Tone) async -> (YourMarcelModel, [VoiceOverTree.Element]) {
        let model = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        model.choose(AvatarLook(code: "frog")!)
        let create = CreateMarcel(model: model)
        await create.next()
        await create.next()
        XCTAssertEqual(create.part, .tone)
        model.tone = tone
        return (model, VoiceOverTree.elements(of: CreateStepContent(create: create)
            .environment(\.fieldsDrawnStill, true)))
    }

    /// Each tone is one button that reads its name, what it means and its example as sentences, and nothing else on
    /// the step reads a card's lines; only the chosen one says "Selected".
    func testOnlyTheChosenToneSaysSelected() async {
        for (tone, chosen) in [(Tone.plain, plain), (.warm, warm), (.playful, playful)] {
            let (_, found) = await toneStep(tone)
            XCTAssertEqual(found.map(\.label), ["Back", "Step 3 of 3", "How should Marcel talk?",
                                                "You can change this any time.", plain, warm, playful], "\(tone)")
            XCTAssertTrue(found.suffix(3).allSatisfy(\.isButton), "\(tone): \(found)")
            XCTAssertEqual(found.filter(\.isSelected).map(\.label), [chosen], "\(tone): \(found)")
        }
    }

    /// A VoiceOver double tap on a tone chooses that tone.
    func testADoubleTapOnAToneChoosesIt() async {
        let (model, found) = await toneStep(.plain)
        let playfulButton = found.first { $0.label == playful }
        XCTAssertEqual(playfulButton?.activate(), true)
        XCTAssertEqual(model.tone, .playful)
        let warmButton = found.first { $0.label == warm }
        XCTAssertEqual(warmButton?.activate(), true)
        XCTAssertEqual(model.tone, .warm)
    }

    /// MAR-259: while a reply arrives, the round button is "Stop", and a double tap on it stops the reply.
    func testWhileAReplyArrivesTheButtonIsStop() {
        var stopped = 0
        let field = ChatComposerField(text: .constant("Next"), placeholder: "Message Marcel…", fieldLabel: "Message",
                                      still: true, sendEnabled: false, stop: { stopped += 1 },
                                      send: { XCTFail("not sent") })
        let found = VoiceOverTree.elements(of: field)

        let stop = found.first { $0.label == "Stop" }
        XCTAssertEqual(stop?.isButton, true, "\(found)")
        XCTAssertFalse(found.contains { $0.label == "Send" })
        XCTAssertEqual(stop?.activate(), true)
        XCTAssertEqual(stopped, 1)
    }

    /// Otherwise it is "Send".
    func testWithoutAReplyToStopTheButtonIsSend() {
        let field = ChatComposerField(text: .constant("Next"), placeholder: "Message Marcel…", fieldLabel: "Message",
                                      still: true, send: {})
        let found = VoiceOverTree.elements(of: field)

        XCTAssertTrue(found.contains { $0.label == "Send" && $0.isButton }, "\(found)")
        XCTAssertFalse(found.contains { $0.label == "Stop" })
    }

    /// MAR-346, ADR-030: the message box has one button on the right, never more: Send when there is something to send,
    /// Stop while Marcel answers, and nothing while the box is empty (the microphone comes there with
    /// design/spoken-conversation). The plus on the left is the only other button.
    func testTheMessageBoxNeverShowsMoreThanOneButtonOnTheRight() {
        let plus = AnyView(Button("Add a photo or file") {})
        func right(_ text: String, answering: Bool = false, attached: Bool = false) -> [String] {
            let field = ChatComposerField(text: .constant(text), placeholder: "Message Marcel…", fieldLabel: "Message",
                                          still: true, sendEnabled: !answering, stop: answering ? {} : nil,
                                          plus: plus, hasAttachments: attached, send: {}, accessory: { EmptyView() })
            return VoiceOverTree.elements(of: field).filter(\.isButton).map(\.label).filter { $0 != "Add a photo or file" }
        }

        XCTAssertEqual(right(""), [], "an empty box has no button on the right until the microphone is built")
        XCTAssertEqual(right("   "), [], "spaces are nothing to send")
        XCTAssertEqual(right("Next"), ["Send"])
        XCTAssertEqual(right("", attached: true), ["Send"], "a photo alone can be sent")
        XCTAssertEqual(right("", answering: true), ["Stop"])
        XCTAssertEqual(right("Next", answering: true), ["Stop"], "Stop, not Stop and Send")
    }

    /// A stopped reply says so, after its words.
    func testAStoppedReplySaysItWasStopped() {
        let found = VoiceOverTree.elements(of: MarcelReply(text: "Once upon", work: nil, jobLines: [], stopped: true))
        XCTAssertEqual(found.map(\.label), ["Once upon", "You stopped this reply."])
    }

    /// The avatar at the top of the conversation is one button with the assistant's name. That nothing sits inside it
    /// (the avatar's own "Juno is free" was a second button there) only `hands.py screen` shows: this tree never lists
    /// what is inside an element.
    func testTheAvatarIsOneButtonWithTheAssistantsName() {
        let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .idle, word: nil) {})
        XCTAssertEqual(found.map(\.label), ["Juno"])
        XCTAssertEqual(found.first?.hint, ChatAvatarButton.hint)
        XCTAssertEqual(found.first?.value, "")
        XCTAssertEqual(found.first?.isButton, true)
        XCTAssertEqual(found.first?.isHeader, true)
    }

    /// A VoiceOver double tap on the avatar opens "Your Marcel".
    func testADoubleTapOnTheAvatarOpensYourMarcel() {
        var opened = 0
        let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .idle, word: nil) { opened += 1 })
        XCTAssertEqual(found.first?.activate(), true)
        XCTAssertEqual(opened, 1)
    }

    /// With a status word under it, the avatar reads the name and the word, once.
    func testTheAvatarReadsItsStatusWordOnce() {
        let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .thinking, word: "answering") {})
        XCTAssertEqual(found.map(\.label), ["Juno, answering"])
    }

    // MARK: The look step (MAR-173)

    private let rows = ["Savanna", "Water", "Night and stories"]

    /// What VoiceOver reads on the look step, top to bottom: each row's name as a heading, then its five avatars by
    /// their words, as buttons.
    private func expectedLook() -> [String] {
        zip(rows, AvatarLook.readyMade).flatMap { name, looks in [name] + looks.map(\.inWords) }
    }

    private func lookStep(_ model: YourMarcelModel) -> [VoiceOverTree.Element] {
        VoiceOverTree.elements(of: AvatarChoice(model: model).memberAvatar(model.avatar))
    }

    func testTheLookStepReadsTheRowHeadingsTheAvatarsWordsAndSelected() {
        let model = YourMarcelModel(assistant: Assistant(name: "Juno", avatar: "giraffe"), client: HandAssistant()) { _ in }
        let found = lookStep(model)
        XCTAssertEqual(found.map(\.label), expectedLook())
        XCTAssertEqual(found.filter(\.isHeader).map(\.label), rows)
        XCTAssertEqual(found.filter(\.isButton).count, 15)
        XCTAssertTrue(found.contains { $0.label == "A golden giraffe with chestnut patches and a bow" })
        XCTAssertEqual(found.filter(\.isSelected).map(\.label), ["A golden giraffe with chestnut patches and a bow"])
    }

    /// Tapping an avatar chooses it and the screen takes its colours at once; "Continue" then saves its code.
    func testTappingAnAvatarAndContinueSavesItsCode() async {
        let client = HandAssistant()
        let model = YourMarcelModel(assistant: .marcel, client: client) { _ in }
        let create = CreateMarcel(model: model)
        let duck = AvatarLook(code: "duck")!

        XCTAssertEqual(lookStep(model).first { $0.label == duck.inWords }?.activate(), true)
        XCTAssertEqual(model.avatar, duck)
        XCTAssertEqual(MemberLook(model.avatar), MemberLook(duck), "the colours follow at once")
        XCTAssertEqual(lookStep(model).filter(\.isSelected).map(\.label), [duck.inWords])

        let buttons = VoiceOverTree.elements(of: CreateStepButtons(create: create).memberAvatar(model.avatar))
        XCTAssertEqual(buttons.first { $0.label == "Continue" }?.activate(), true)
        for _ in 0..<2000 where create.part == .avatar { try? await Task.sleep(for: .milliseconds(1)) }
        XCTAssertEqual(client.asked, [AssistantChange(avatar: "duck")])
        XCTAssertEqual(create.part, .name)
    }

    /// A member whose saved code the app no longer knows sees the stand-in, and the look opens with nothing chosen.
    func testAnUnknownCodeShowsTheStandInAndNothingChosen() {
        let dragon = Assistant(name: "Juno", avatar: "dragon")
        XCTAssertTrue(dragon.look.isStandIn)
        let model = YourMarcelModel(assistant: dragon, client: HandAssistant()) { _ in }
        model.startOver()
        XCTAssertTrue(model.avatar.isStandIn)
        let found = lookStep(model)
        XCTAssertEqual(found.map(\.label), expectedLook())
        XCTAssertTrue(found.filter(\.isSelected).isEmpty, "\(found)")
        let buttons = VoiceOverTree.elements(of: PartButtons(model: model, title: "Continue",
                                                             canSave: model.canSave(.avatar)) {})
        XCTAssertEqual(buttons.first { $0.label == "Continue" }?.traits.contains(.notEnabled), true, "nothing chosen")
    }

    /// MAR-210: when a connection needs the member, the avatar says so, as its orange mark shows it.
    func testTheAvatarSaysHowManyConnectionsNeedTheMember() {
        for (count, said) in [(1, "1 connection needs you"), (2, "2 connections need you")] {
            let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .idle, word: nil,
                                                                    needsYou: count) {})
            XCTAssertEqual(found.map(\.label), ["Juno"])
            XCTAssertEqual(found.first?.value, said)
            XCTAssertEqual(found.first?.hint, ChatAvatarButton.hint)
        }
    }
}
