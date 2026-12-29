import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// MAR-227: a card Marcel shows, described in A2UI, drawn under its words in the app's look. A button only puts its
/// words in the message field; the card never sends anything by itself. VoiceOver reads the card part by part.
@MainActor
final class ShownCardTests: XCTestCase {
    static let look = MemberLook.standIn

    static let trains = A2UICard(root: .column([
        .text("Trains to Ghent", style: .heading),
        .list([
            .row([.text("08:12", style: .body), .text("Platform 4", style: .body)]),
            .row([.text("08:42", style: .body), .text("Platform 2", style: .body)]),
        ], horizontal: false),
        .text("Times from the NMBS, a minute ago.", style: .caption),
        .button(words: "Remind me", fills: "Remind me of the 08:12 train"),
    ]), text: "Trains to Ghent")

    /// Marcel's words with the card under them, as in the conversation.
    private struct Conversation: View {
        var said: String
        var card: A2UICard

        @Environment(\.colorScheme) private var scheme

        var body: some View {
            VStack(alignment: .leading, spacing: 12) {
                MarcelReply(text: said, jobLines: [])
                ShownCard(card: card, look: ShownCardTests.look, fill: { _ in })
            }
            .padding(16)
            .frame(maxWidth: .infinity)
            .background(Neutral.background(scheme).color)
        }
    }

    // MARK: Its look

    func testACardUnderMarcelsWords() {
        Snapshot.assert(Conversation(said: "Here are the next two.", card: Self.trains), named: "ShownCard",
                        variants: [.light, .dark, .largestText, .darkLargestText], padding: 0)
    }

    func testACardTheAppCannotDrawIsItsWords() {
        Snapshot.assert(Conversation(said: "Here.", card: A2UICard(root: nil, text: "Trains to Ghent\n08:12")),
                        named: "ShownCardWords", variants: [.light, .dark], padding: 0)
    }

    /// MAR-8's card of a connection Marcel offers, which had no pictures yet.
    func testTheCardOfAConnectionOffered() {
        let card = OfferCard(ConnectionOffer(connection: "mail", name: "Mail"), connection: nil, assistant: "Marcel")
        Snapshot.assert(ConnectionOfferCard(card: card, look: Self.look, connect: {}), named: "ConnectionOfferCard",
                        variants: [.light, .dark, .largestText])
    }

    func testTheCardOfAConnectionThatIsOn() {
        let card = OfferCard(ConnectionOffer(connection: "mail", name: "Mail"), connection: Sample.make("mail", .on),
                             assistant: "Marcel")
        Snapshot.assert(ConnectionOfferCard(card: card, look: Self.look, connect: {}), named: "ConnectionOfferCardOn",
                        variants: [.light, .dark])
    }

    // MARK: VoiceOver

    func testVoiceOverReadsTheCardPartByPart() {
        let found = VoiceOverTree.elements(of: ShownCard(card: Self.trains, look: Self.look, fill: { _ in }))

        XCTAssertEqual(found.map(\.label), ["Trains to Ghent", "08:12", "Platform 4", "08:42", "Platform 2",
                                            "Times from the NMBS, a minute ago.", "Remind me"])
        XCTAssertEqual(found.first?.isHeader, true)
        let button = found.last
        XCTAssertEqual(button?.isButton, true)
        XCTAssertEqual(button?.hint, "Puts these words in your message. Nothing is sent.")
    }

    func testVoiceOverNamesAPicture() {
        let card = A2UICard(root: .column([.image(URL(string: "https://example.org/a.png")!), .text("Ghent", style: .body)]),
                            text: "Ghent")
        let found = VoiceOverTree.elements(of: ShownCard(card: card, look: Self.look, fill: { _ in }))

        XCTAssertEqual(found.map(\.label), ["Picture", "Ghent"])
    }

    func testVoiceOverReadsTheWordsOfACardTheAppCannotDraw() {
        let found = VoiceOverTree.elements(of: ShownCard(card: A2UICard(root: nil, text: "Trains to Ghent"),
                                                         look: Self.look, fill: { _ in }))
        XCTAssertEqual(found.map(\.label), ["Trains to Ghent"])
    }

    // MARK: A button never sends

    func testATapOnAButtonOnlyFillsTheMessageField() {
        var filled: [String] = []
        let found = VoiceOverTree.elements(of: ShownCard(card: Self.trains, look: Self.look, fill: { filled.append($0) }))

        found.last?.activate()

        XCTAssertEqual(filled, ["Remind me of the 08:12 train"])
    }

    func testACardInTheStreamIsShownAndItsButtonSendsNothing() async {
        let transport = HandTransport()
        let model = ChatModel(transport: transport, unsent: MemoryUnsentStore())
        model.draft = "When are the trains?"
        let turn = model.send()
        await until { transport.sent == ["When are the trains?"] }
        transport.say("Here are the next two.")
        transport.useTool("show")
        transport.toolDone("show")
        transport.show(Self.trains)
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages.last?.cards, [Self.trains])

        model.fill("Remind me of the 08:12 train")
        try? await Task.sleep(for: .milliseconds(50))

        XCTAssertEqual(model.draft, "Remind me of the 08:12 train")
        XCTAssertEqual(transport.sent, ["When are the trains?"], "nothing more was sent")
        XCTAssertEqual(model.messages.count, 2)
    }

    func testAButtonPutsItsWordsInPlaceOfWhatWasTyped() {
        let model = ChatModel(transport: HandTransport(), unsent: MemoryUnsentStore())
        model.draft = "half a thought"

        model.fill("Tell me more")

        XCTAssertEqual(model.draft, "Tell me more")
    }

    // MARK: In the feed

    func testTheCardStandsUnderMarcelsReplyInTheFeed() {
        let message = ChatMessage(id: "r", author: .marcel, text: "Here are the next two.", cards: [Self.trains])
        var filled: [String] = []
        let found = VoiceOverTree.elements(of: FeedRow(message: message, look: Self.look, fill: { filled.append($0) }))

        XCTAssertEqual(found.map(\.label).suffix(2), ["Times from the NMBS, a minute ago.", "Remind me"])
        found.last?.activate()
        XCTAssertEqual(filled, ["Remind me of the 08:12 train"])
    }

    /// One connection offered twice in one reply is two cards (MAR-8's review): each has an id of its own in the feed.
    func testOneConnectionOfferedTwiceIsTwoCards() {
        let mail = ConnectionOffer(connection: "mail", name: "Mail")
        let message = ChatMessage(id: "r", author: .marcel, text: "", offers: [mail, mail])
        let found = VoiceOverTree.elements(of: FeedRow(message: message, look: Self.look))

        XCTAssertEqual(found.filter { $0.label == "Connect Mail" }.count, 2)
    }

    private func until(_ condition: () -> Bool) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened")
    }
}
