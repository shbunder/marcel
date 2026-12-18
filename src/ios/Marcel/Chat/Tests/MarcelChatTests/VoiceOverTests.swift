import AvatarKit
import MarcelCore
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
    private func toneStep(_ tone: Tone) async -> [VoiceOverTree.Element] {
        let model = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        let create = CreateMarcel(model: model)
        await create.next()
        await create.next()
        XCTAssertEqual(create.part, .tone)
        model.tone = tone
        return VoiceOverTree.elements(of: CreateStepContent(create: create).environment(\.fieldsDrawnStill, true))
    }

    /// Each tone is one button that reads its name, what it means and its example as sentences; only the chosen one
    /// says "Selected".
    func testOnlyTheChosenToneSaysSelected() async {
        for (tone, chosen) in [(Tone.plain, plain), (.warm, warm), (.playful, playful)] {
            let found = await toneStep(tone)
            let tones = found.filter { [plain, warm, playful].contains($0.label) }
            XCTAssertEqual(tones.map(\.label), [plain, warm, playful], "\(tone): \(found)")
            XCTAssertTrue(tones.allSatisfy(\.isButton), "\(tone): \(found)")
            XCTAssertEqual(found.filter(\.isSelected).map(\.label), [chosen], "\(tone): \(found)")
            XCTAssertFalse(found.contains { $0.label == "Selected" }, "\(tone): the tick is read: \(found)")
        }
    }

    /// The avatar at the top of the conversation is one button with the assistant's name, nothing inside it.
    func testTheAvatarIsOneButtonWithTheAssistantsName() {
        let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .idle, word: nil) {})
        XCTAssertEqual(found.map(\.label), ["Juno"])
        XCTAssertEqual(found.first?.hint, "Shows your connections, settings and this phone")
        XCTAssertEqual(found.first?.isButton, true)
        XCTAssertEqual(found.first?.isHeader, true)
    }

    /// With a status word under it, the avatar reads the name and the word, once.
    func testTheAvatarReadsItsStatusWordOnce() {
        let found = VoiceOverTree.elements(of: ChatAvatarButton(name: "Juno", avatar: .thinking, word: "answering") {})
        XCTAssertEqual(found.map(\.label), ["Juno, answering"])
    }
}
