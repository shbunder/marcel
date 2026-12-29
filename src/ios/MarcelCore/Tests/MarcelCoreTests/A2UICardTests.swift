import Foundation
import XCTest

@testable import MarcelCore

/// MAR-227: a card Marcel shows, described in A2UI, read from the stream and from the conversation the app loads. The
/// content is as marcel-agent writes it (src/agent/tests/unit/test_cards.py, TRAINS).
final class A2UICardTests: XCTestCase {
    static let trains = """
    {"version": "1.0", "text": "Trains to Ghent\\n08:12\\nPlatform 4\\nRemind me", "components": [
        {"id": "root", "component": "Column", "children": ["title", "times", "ask"]},
        {"id": "title", "component": "Text", "text": "Trains to Ghent", "variant": "h3"},
        {"id": "times", "component": "List", "children": ["t1"], "direction": "vertical"},
        {"id": "t1", "component": "Row", "children": ["t1a", "t1b"]},
        {"id": "t1a", "component": "Text", "text": "08:12"},
        {"id": "t1b", "component": "Text", "text": "Platform 4"},
        {"id": "ask", "component": "Button", "child": "ask-label",
         "action": {"event": {"name": "fill", "userMessage": "Remind me of the 08:12 train"}}},
        {"id": "ask-label", "component": "Text", "text": "Remind me"}
    ]}
    """

    static let drawn = A2UICard.Part.column([
        .text("Trains to Ghent", style: .heading),
        .list([.row([.text("08:12", style: .body), .text("Platform 4", style: .body)])], horizontal: false),
        .button(words: "Remind me", fills: "Remind me of the 08:12 train"),
    ])

    private func card(_ content: String) -> A2UICard? { A2UICard(content: Data(content.utf8)) }

    private func event(_ content: String) -> String {
        #"data: {"type": "ACTIVITY_SNAPSHOT", "messageId": "call-1-card", "activityType": "a2ui_card", "content": "#
            + content.replacingOccurrences(of: "\n", with: "") + "}"
    }

    // MARK: Read

    func testACardIsReadAsItsParts() {
        XCTAssertEqual(card(Self.trains)?.root, Self.drawn)
        XCTAssertEqual(card(Self.trains)?.text, "Trains to Ghent\n08:12\nPlatform 4\nRemind me")
    }

    func testAButtonWithoutWordsOfItsOwnFillsInItsLabel() {
        let content = """
        {"version": "1.0", "components": [
            {"id": "root", "component": "Button", "child": "l", "action": {"event": {"name": "more"}}},
            {"id": "l", "component": "Text", "text": "Tell me more"}]}
        """
        XCTAssertEqual(card(content)?.root, .button(words: "Tell me more", fills: "Tell me more"))
    }

    /// A button that would call a function, as A2UI can, is not one the app draws.
    func testAButtonThatCallsAFunctionIsNotDrawn() {
        let content = """
        {"version": "1.0", "text": "Open", "components": [
            {"id": "root", "component": "Button", "child": "l", "action": {"functionCall": {"call": "openUrl"}}},
            {"id": "l", "component": "Text", "text": "Open"}]}
        """
        XCTAssertNil(card(content)?.root)
    }

    func testAnImageOnlyFromAnHttpsAddress() {
        func image(_ address: String) -> A2UICard? {
            card(#"{"version": "1.0", "text": "x", "components": [{"id": "root", "component": "Image", "url": "\#(address)"}]}"#)
        }
        XCTAssertEqual(image("https://example.org/a.png")?.root, .image(URL(string: "https://example.org/a.png")!))
        XCTAssertNil(image("http://example.org/a.png")?.root)
        XCTAssertNil(image("file:///etc/passwd")?.root)
    }

    /// What the app cannot draw in full (a newer version, a kind it does not know, a part used twice or missing, a field
    /// to type in) is shown as the card's words alone; without words there is no card.
    func testACardTheAppCannotDrawIsShownAsItsWords() {
        let cannot = [
            Self.trains.replacingOccurrences(of: "\"1.0\"", with: "\"0.8\""),
            Self.trains.replacingOccurrences(of: "\"text\": \"08:12\"", with: "\"text\": {\"path\": \"/time\"}"),
            Self.trains.replacingOccurrences(of: "\"id\": \"root\"", with: "\"id\": \"top\""),
            Self.trains.replacingOccurrences(of: "\"Row\"", with: "\"TextField\""),
            Self.trains.replacingOccurrences(of: "[\"t1a\", \"t1b\"]", with: "[\"t1a\", \"t1a\"]"),
            Self.trains.replacingOccurrences(of: "[\"t1a\", \"t1b\"]", with: "[\"t1a\", \"nowhere\"]"),
            Self.trains.replacingOccurrences(of: "[\"t1a\", \"t1b\"]", with: "[\"t1a\", \"root\"]"),
        ]
        for content in cannot {
            XCTAssertNil(card(content)?.root, content)
            XCTAssertEqual(card(content)?.text, "Trains to Ghent\n08:12\nPlatform 4\nRemind me")
        }
        XCTAssertNil(card(#"{"version": "1.0", "components": []}"#))
        XCTAssertEqual(card(#"{"text": "no components"}"#), A2UICard(root: nil, text: "no components"))
    }

    func testACardTooDeepIsShownAsItsWords() {
        let ids = ["root"] + (1...10).map { "c\($0)" }
        let nested = zip(ids, ids.dropFirst()).map { #"{"id": "\#($0)", "component": "Column", "children": ["\#($1)"]}"# }
        let content = #"{"version": "1.0", "text": "deep", "components": ["#
            + (nested + [#"{"id": "c10", "component": "Text", "text": "deep"}"#]).joined(separator: ",") + "]}"
        XCTAssertNil(card(content)?.root)
        XCTAssertEqual(card(content)?.text, "deep")
    }

    // MARK: In the stream

    func testACardArrivesInTheStreamAsACardOfTheReply() {
        let reply = Reply.reading([
            #"data: {"type": "RUN_STARTED", "runId": "r"}"#,
            #"data: {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m", "delta": "Here they are."}"#,
            #"data: {"type": "TOOL_CALL_START", "toolCallId": "call-1", "toolCallName": "show"}"#,
            #"data: {"type": "TOOL_CALL_RESULT", "toolCallId": "call-1"}"#,
            event(Self.trains),
            #"data: {"type": "RUN_FINISHED"}"#,
        ])

        XCTAssertEqual(reply.cards.map(\.root), [Self.drawn])
        XCTAssertEqual(reply.shownText, "Here they are.")
        XCTAssertEqual(reply.outcome, .finished)
    }

    func testACardAloneIsSomethingToShow() {
        let reply = Reply.reading([#"data: {"type": "RUN_STARTED", "runId": "r"}"#, event(Self.trains)])
        XCTAssertTrue(reply.hasContent)
    }

    func testAnActivityThatIsNoCardChangesNothing() {
        let reply = Reply.reading([event(#"{"nothing": 1}"#)])
        XCTAssertEqual(reply.cards, [])
    }

    // MARK: After a reload

    func testACardComesBackWithTheConversation() throws {
        let json = """
        {"messages": [
            {"id": "a", "role": "user", "content": "When are the trains?"},
            {"id": "b", "role": "assistant", "content": "Here they are.",
             "toolCalls": [{"id": "t1", "type": "function", "function": {"name": "show", "arguments": "{}"}}]},
            {"id": "c", "role": "tool", "toolCallId": "t1", "content": "The card is shown."},
            {"id": "d", "role": "activity", "activityType": "a2ui_card", "content": \(Self.trains)},
            {"id": "d2", "role": "activity", "activityType": "a2ui_card", "content": {"nothing": 1}},
            {"id": "e", "role": "user", "content": "Thanks"}
        ], "times": {}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.text), ["When are the trains?", "Here they are.", "Thanks"])
        XCTAssertEqual(rows.map { $0.cards.map(\.root) }, [[], [Self.drawn], []])
    }

    func testACardIsKeptOnThePhone() throws {
        let message = ChatMessage(id: "a", author: .marcel, text: "", cards: [try XCTUnwrap(card(Self.trains))])
        let again = try JSONDecoder().decode(ChatMessage.self, from: JSONEncoder().encode(message))

        XCTAssertEqual(again, message)
    }

    func testAMessageKeptBeforeCardsHasNone() throws {
        let kept = #"{"id":"a","author":"marcel","text":"Hi","isArriving":false,"jobLines":[]}"#
        XCTAssertEqual(try JSONDecoder().decode(ChatMessage.self, from: Data(kept.utf8)).cards, [])
    }

    // MARK: Offers from the history (MAR-8's review)

    /// An offer with an empty id or name is left out of the history, as it is left out of the stream.
    func testAnOfferWithAnEmptyIdOrNameIsLeftOutOfTheHistory() throws {
        let json = """
        {"messages": [
            {"id": "b", "role": "assistant", "content": "Connect it."},
            {"id": "d", "role": "activity", "activityType": "connection_offer", "content": {"connection": "", "name": "Mail"}},
            {"id": "e", "role": "activity", "activityType": "connection_offer", "content": {"connection": "mail", "name": ""}},
            {"id": "f", "role": "activity", "activityType": "connection_offer", "content": {"connection": "mail", "name": "Mail"}}
        ], "times": {}}
        """
        let rows = try ConversationHistory.messages(from: Data(json.utf8))

        XCTAssertEqual(rows.map(\.offers), [[ConnectionOffer(connection: "mail", name: "Mail")]])
    }
}
