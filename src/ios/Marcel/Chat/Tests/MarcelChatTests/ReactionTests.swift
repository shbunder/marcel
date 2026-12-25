import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The member reacts to Marcel's message with any emoji (MAR-244): it shows at once, goes to the backend, goes back to
/// what it was when the backend refuses it, and VoiceOver reads it with the message.
@MainActor
final class ReactionTests: XCTestCase {
    private var transport: HandTransport!
    private var model: ChatModel!

    private let conversation = [
        ChatMessage(id: "msg-1", author: .member, text: "Book the dentist"),
        ChatMessage(id: "e1.0", author: .marcel, text: "Booked for Tuesday."),
        ChatMessage(id: "msg-2", author: .member, text: "Thanks"),
        ChatMessage(id: "e2.0", author: .marcel, text: "You're welcome.", reaction: "🙏"),
    ]

    override func setUp() async throws {
        transport = HandTransport()
        transport.conversationIs(conversation)
        model = ChatModel(transport: transport)
        await model.reload()
    }

    private func reaction(_ id: String) -> String? { model.messages.first { $0.id == id }?.reaction }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    // MARK: The model

    func testTheReactionTheBackendKeepsShowsWithTheMessage() {
        XCTAssertEqual(model.messages.map(\.reaction), [nil, nil, nil, "🙏"])
    }

    func testAReactionShowsAtOnceAndGoesToTheBackend() async {
        let sent = model.react(to: "e1.0", with: "❤️")

        XCTAssertEqual(reaction("e1.0"), "❤️", "before the backend answered")
        await sent?.value
        XCTAssertEqual(transport.reactions.map(\.message), ["e1.0"])
        XCTAssertEqual(transport.reactions.map(\.emoji), ["❤️"])
        XCTAssertEqual(reaction("e1.0"), "❤️")
    }

    func testANewReactionTakesThePlaceOfTheOldOne() async {
        await model.react(to: "e2.0", with: "😂")?.value

        XCTAssertEqual(reaction("e2.0"), "😂")
        XCTAssertEqual(transport.reactions.map(\.emoji), ["😂"])
    }

    func testTakingAReactionAwaySaysSoToTheBackend() async {
        await model.react(to: "e2.0", with: nil)?.value

        XCTAssertNil(reaction("e2.0"))
        XCTAssertEqual(transport.reactions.map(\.message), ["e2.0"])
        XCTAssertEqual(transport.reactions.map(\.emoji), [nil])
    }

    func testAReactionTheBackendRefusesGoesBackToWhatItWas() async {
        transport.reactingFails = TransportError.refused(404)

        await model.react(to: "e2.0", with: "👍")?.value

        XCTAssertEqual(reaction("e2.0"), "🙏")
        XCTAssertFalse(model.signedOut)
    }

    func testAReactionWhileOutOfReachGoesBackToWhatItWas() async {
        transport.reactingFails = TransportError.unreachable

        await model.react(to: "e1.0", with: "👍")?.value

        XCTAssertNil(reaction("e1.0"))
    }

    func testAPhoneTheBackendNoLongerKnowsIsSignedOut() async {
        transport.reactingFails = TransportError.signedOut

        await model.react(to: "e1.0", with: "👍")?.value

        XCTAssertTrue(model.signedOut)
    }

    func testOnlyMarcelsCompleteMessagesTakeAReaction() async {
        XCTAssertNil(model.react(to: "msg-1", with: "👍"), "the member's own message")
        XCTAssertNil(model.react(to: "no-such-message", with: "👍"))
        XCTAssertNil(model.react(to: "e2.0", with: "🙏"), "the same one again changes nothing")
        XCTAssertFalse(model.canReact(to: ChatMessage(author: .marcel, text: "Hal", isArriving: true)))
        XCTAssertFalse(model.canReact(to: conversation[0]))
        XCTAssertTrue(model.canReact(to: conversation[1]))
        try? await Task.sleep(for: .milliseconds(20))
        XCTAssertTrue(transport.reactions.isEmpty)
        XCTAssertNil(reaction("msg-1"))
    }

    func testAReplyThatJustArrivedIsReactedToByTheIdTheBackendGaveIt() async {
        model.draft = "And Wednesday?"
        let turn = model.send()
        await until("it was sent") { transport.sent == ["And Wednesday?"] }
        transport.say("Wednesday is free.")
        transport.finish()
        await turn?.value
        let arrived = try! XCTUnwrap(model.messages.last)
        XCTAssertEqual(arrived.author, .marcel)
        let asked = try! XCTUnwrap(transport.sentAs.last?.id)
        transport.conversationIs(conversation + [
            ChatMessage(id: asked, author: .member, text: "And Wednesday?"),
            ChatMessage(id: "e3.0", author: .marcel, text: "Wednesday is free."),
        ])

        await model.react(to: arrived.id, with: "👍")?.value

        XCTAssertEqual(transport.reactions.map(\.message), ["e3.0"])
        XCTAssertEqual(reaction("e3.0"), "👍")
    }

    // MARK: Choosing

    func testTheSixQuickOnesAreTheOnesDrawn() {
        XCTAssertEqual(Reacting.quick, ["❤️", "😂", "👍", "😮", "😢", "🙏"])
    }

    func testTappingYourOwnTakesItAwayAndAnotherTakesItsPlace() {
        var chosen: [String?] = []
        let reacting = Reacting(current: "👍") { chosen.append($0) }

        reacting.tap("👍")
        reacting.tap("❤️")

        XCTAssertEqual(chosen, [nil, "❤️"])
        XCTAssertEqual(reacting.name(of: "👍"), "Take away 👍")
        XCTAssertEqual(reacting.name(of: "❤️"), "React ❤️")
    }

    func testTheFirstEmojiTypedIsTheOneChosen() {
        XCTAssertEqual(EmojiTyped.first(in: "👍🏽"), "👍🏽")
        XCTAssertEqual(EmojiTyped.first(in: "a 👨‍👩‍👧"), "👨‍👩‍👧")
        XCTAssertEqual(EmojiTyped.first(in: "🇧🇪"), "🇧🇪")
        XCTAssertEqual(EmojiTyped.first(in: "❤️"), "❤️")
        XCTAssertNil(EmojiTyped.first(in: "abc 123 #"))
        XCTAssertNil(EmojiTyped.first(in: ""))
    }

    // MARK: VoiceOver

    func testVoiceOverReadsTheReactionAfterTheMessage() {
        let found = VoiceOverTree.elements(of: MarcelReply(text: "Booked for Tuesday.", work: nil, jobLines: [],
                                                           reaction: "🙏", react: { _ in }))

        XCTAssertEqual(found.map(\.label), ["Booked for Tuesday.", "You reacted 🙏"], "\(found)")
        let badge = found[1]
        XCTAssertTrue(badge.isButton)
        XCTAssertEqual(badge.hint, "Takes your reaction away")
    }

    func testVoiceOverCanReactFromEveryPartOfMarcelsMessage() {
        let found = VoiceOverTree.elements(of: MarcelReply(text: "## Tuesday\n\nBooked.", work: nil, jobLines: [],
                                                           react: { _ in }))

        for label in ["Tuesday", "Booked."] {
            XCTAssertEqual(Set(found.first { $0.label == label }?.actions ?? []), ["Copy", "Share", "React"], "\(found)")
        }
    }

    func testNothingToReactWithWhileTheMessageIsArriving() {
        let found = VoiceOverTree.elements(of: MarcelReply(text: "Booked", work: nil, jobLines: [], isArriving: true,
                                                           react: { _ in }))

        XCTAssertFalse(found.contains { $0.actions.contains("React") }, "\(found)")
    }

    func testTheBadgeTakesTheReactionAway() {
        var chosen: [String?] = ["unchanged"]
        let reply = MarcelReply(text: "Booked.", work: nil, jobLines: [], reaction: "😂", react: { chosen = [$0] })
        let badge = VoiceOverTree.elements(of: reply).first { $0.label == "You reacted 😂" }

        XCTAssertNotNil(badge)
        badge?.object.accessibilityActivate()

        XCTAssertEqual(chosen, [nil])
    }
}
