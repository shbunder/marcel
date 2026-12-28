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
        XCTAssertEqual(found.first?.hint, "Opens the menu: your connections, settings and this phone")
        XCTAssertEqual(found.first?.value, "")
        XCTAssertEqual(found.first?.isButton, true)
        XCTAssertEqual(found.first?.isHeader, true)
    }

    /// A VoiceOver double tap on the avatar opens the sheet.
    func testADoubleTapOnTheAvatarOpensTheSheet() {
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

    /// MAR-210: when a connection needs the member, the avatar says so, as its orange mark shows it.
    func testTheAvatarSaysHowManyConnectionsNeedTheMember() {
        for (count, said) in [(1, "1 connection needs you"), (2, "2 connections need you")] {
            let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .idle, word: nil,
                                                                    needsYou: count) {})
            XCTAssertEqual(found.map(\.label), ["Juno"])
            XCTAssertEqual(found.first?.value, said)
            XCTAssertEqual(found.first?.hint, "Opens the menu: your connections, settings and this phone")
        }
    }
}
