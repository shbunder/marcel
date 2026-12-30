import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// What the member's Marcel remembers (MAR-240): the "remembered" mark under a reply, the Memory page in "Your Marcel",
/// one note with where it was learned, "Forget this", and the way back to the reply that wrote it.
@MainActor
final class MemoryTests: XCTestCase {
    private let tea = MemoryNote(name: "drinks.md", line: "Ann likes tea", text: "# Ann likes tea\n- With milk, no sugar.",
                                 learned: .init(messageId: "7.2", at: Date(timeIntervalSince1970: 1_798_632_000)))
    private let ben = MemoryNote(name: "ben.md", line: "Ben is her brother", text: "Ben is her brother.")
    private let old = MemoryNote(name: "MEMORY.md", line: "Index", text: "# Index\n- ben.md")

    private func memory() -> MemoryInTheApp {
        MemoryInTheApp(groups: [MemoryGroup(title: nil, notes: [MemoryLine(name: old.name, line: old.line)]),
                                MemoryGroup(title: "People", notes: [MemoryLine(name: ben.name, line: ben.line),
                                                                     MemoryLine(name: tea.name, line: tea.line)])],
                       notes: [tea, ben, old])
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    // MARK: The mark in the conversation

    func testANoteMarcelWritesShowsTheRememberedMarkUnderTheReplyAsItArrives() async {
        let transport = HandTransport()
        let model = ChatModel(transport: transport)
        model.draft = "I like tea"
        let turn = model.send()
        await until("sent") { transport.sent == ["I like tea"] }

        transport.useTool("write_memory")
        transport.toolDone("write_memory")
        transport.remembered(Remembered(id: "c1-remembered", note: "drinks.md", text: "Ann likes tea"))
        await until("the mark shows") { model.messages.count == 2 && !model.messages[1].remembered.isEmpty }
        transport.say("Noted.")
        transport.finish()
        await turn?.value

        XCTAssertEqual(model.messages[1].remembered, [Remembered(id: "c1-remembered", note: "drinks.md", text: "Ann likes tea")])
        XCTAssertEqual(model.messages[1].text, "Noted.")
    }

    /// A reply whose only news is the mark still shows it: the row is drawn for it.
    func testAReplyWithOnlyAMarkDrawsIt() {
        let mark = Remembered(id: "m", note: "drinks.md", text: "Ann likes tea")
        let row = ChatMessage(id: "r", author: .marcel, text: "", remembered: [mark])
        let found = VoiceOverTree.elements(of: FeedRow(message: row, look: .standIn)
            .environment(\.openRememberedNote) { _ in })
        XCTAssertEqual(found.map(\.label), ["Remembered: Ann likes tea"])
    }

    /// VoiceOver reads what was remembered, as one button that opens the note; a double tap opens it.
    func testVoiceOverReadsTheMarkAndADoubleTapOpensTheNote() {
        var opened: [Remembered] = []
        let mark = Remembered(id: "m", note: "drinks.md", text: "Ann likes tea")
        let found = VoiceOverTree.elements(of: MarcelReply(text: "Noted.", work: nil, jobLines: [], remembered: [mark])
            .environment(\.openRememberedNote) { opened.append($0) })
        let button = found.first { $0.label == "Remembered: Ann likes tea" }
        XCTAssertEqual(button?.isButton, true, "\(found)")
        XCTAssertEqual(button?.hint, "Opens the note in your memory")
        XCTAssertEqual(button?.activate(), true)
        XCTAssertEqual(opened, [mark])
    }

    /// Where nothing can open it (a side chat), the mark only shows: it says so by having no hint.
    func testAMarkNothingCanOpenHasNoHint() {
        let found = VoiceOverTree.elements(of: RememberedMark(mark: Remembered(id: "m", note: "n.md", text: "")))
        XCTAssertEqual(found.map(\.label), ["Remembered"])
        XCTAssertEqual(found.first?.hint, "")
    }

    // MARK: Back to the reply

    func testShowInTheConversationFindsTheReplyByItsMarkElseTheNewestOfTheNote() async {
        let first = ChatMessage(id: "a", author: .marcel, text: "One",
                                remembered: [Remembered(id: "1.1", note: "drinks.md", text: "tea")])
        let second = ChatMessage(id: "b", author: .marcel, text: "Two",
                                 remembered: [Remembered(id: "2.1", note: "drinks.md", text: "coffee")])
        let model = ChatModel(transport: HandTransport(), messages: [first, second])

        let byItsMark = await model.showRemembered(note: "drinks.md", mark: "1.1")
        XCTAssertTrue(byItsMark)
        XCTAssertEqual(model.shownRow, "a")
        let byTheNote = await model.showRemembered(note: "drinks.md", mark: "c1-remembered")
        XCTAssertTrue(byTheNote)
        XCTAssertEqual(model.shownRow, "b", "a mark the phone has under another id: the newest reply of the note")
        model.shownRow = nil
        let otherNote = await model.showRemembered(note: "other.md", mark: nil)
        XCTAssertFalse(otherNote)
        XCTAssertNil(model.shownRow)
    }

    func testShowInTheConversationLoadsOlderPagesUntilTheReplyIsThere() async {
        let transport = HandTransport()
        let newest = ChatMessage(id: "z", author: .marcel, text: "Newest")
        transport.conversationIs([newest], older: "p1")
        let model = ChatModel(transport: transport)
        await model.reload()
        let older = ChatMessage(id: "o", author: .member, text: "Older")
        let wrote = ChatMessage(id: "w", author: .marcel, text: "Noted.",
                                remembered: [Remembered(id: "3.1", note: "drinks.md", text: "tea")])
        transport.earlierPagesAre([([older], "p2"), ([wrote], nil)])

        let found = await model.showRemembered(note: "drinks.md", mark: "3.1")

        XCTAssertTrue(found)
        XCTAssertEqual(model.shownRow, "w")
        XCTAssertEqual(model.messages.map(\.id), ["w", "o", "z"])
    }

    func testShowInTheConversationStopsWhenNoOlderPageComes() async {
        let transport = HandTransport()
        transport.conversationIs([ChatMessage(id: "z", author: .marcel, text: "Newest")], older: "p1")
        let model = ChatModel(transport: transport)
        await model.reload()
        transport.earlierFails(TransportError.unreachable)

        let found = await model.showRemembered(note: "drinks.md", mark: nil)

        XCTAssertFalse(found)
        XCTAssertNil(model.shownRow)
    }

    // MARK: The Memory page

    func testTheMemoryPageListsTheGroupsAndANoteOpensWhole() async {
        let model = MemoryModel(client: memory())
        XCTAssertEqual(model.phase, .loading)

        await model.load()
        await model.open(tea.name)

        XCTAssertEqual(model.phase, .loaded)
        XCTAssertEqual(model.groups.map(\.title), [nil, "People"])
        XCTAssertEqual(model.groups[1].notes.map(\.line), ["Ben is her brother", "Ann likes tea"])
        XCTAssertEqual(model.notes[tea.name], .shown(tea))
    }

    func testForgetThisTakesTheNoteOffThePageAndOffTheHomeServer() async {
        let client = memory()
        let model = MemoryModel(client: client)
        await model.load()
        await model.open(tea.name)

        let gone = await model.forget(tea.name)

        XCTAssertTrue(gone)
        let forgotten = await client.forgotten
        XCTAssertEqual(forgotten, [tea.name])
        XCTAssertEqual(model.groups[1].notes.map(\.name), [ben.name])
        XCTAssertNil(model.notes[tea.name])
        await model.load()
        XCTAssertEqual(model.groups.flatMap(\.notes).map(\.name), [old.name, ben.name])
        let indexGone = await model.forget(old.name)
        XCTAssertTrue(indexGone)
        XCTAssertEqual(model.groups.map(\.title), ["People"], "a group left empty goes")
    }

    func testANoteForgottenOnAnotherPhoneCountsAsForgotten() async {
        let model = MemoryModel(client: MemoryInTheApp(groups: [MemoryGroup(title: nil, notes: [MemoryLine(name: "x.md", line: "X")])]))
        await model.load()

        let gone = await model.forget("x.md")
        XCTAssertTrue(gone)
        XCTAssertNil(model.forgetProblem)
        XCTAssertEqual(model.groups, [])
    }

    func testAForgetThatFailsKeepsTheNoteAndSaysWhy() async {
        let client = memory()
        let model = MemoryModel(client: client)
        await model.load()
        await client.fail(with: .outOfReach)

        let gone = await model.forget(tea.name)
        XCTAssertFalse(gone)

        XCTAssertEqual(model.forgetProblem, MemoryError.outOfReach.sentence)
        XCTAssertEqual(model.groups[1].notes.map(\.name), [ben.name, tea.name])
        XCTAssertNil(model.forgetting)
    }

    func testAPageThatDoesNotLoadSaysWhyAndASignedOutPhoneGoesBackToWelcome() async {
        let client = memory()
        let model = MemoryModel(client: client)
        await client.fail(with: .outOfReach)
        await model.load()
        await model.open(tea.name)
        XCTAssertEqual(model.phase, .failed(MemoryError.outOfReach.sentence))
        XCTAssertEqual(model.notes[tea.name], .failed(MemoryError.outOfReach.sentence))
        XCTAssertFalse(model.signedOut)

        await client.fail(with: .signedOut)
        await model.load()
        XCTAssertTrue(model.signedOut)
    }

    func testANoteNoLongerThereSaysSo() async {
        let model = MemoryModel(client: memory())
        await model.open("gone.md")
        XCTAssertEqual(model.notes["gone.md"], .failed("This note is no longer in your memory."))
    }

    // MARK: Your Marcel

    func testYourMarcelHasTheMemoryRowAfterBehaviourWhenThereIsAMemory() {
        XCTAssertEqual(YourMarcelRow.rows(.marcel, needsYou: 0, memory: true).map(\.id),
                       [.lookAndName, .behaviour, .memory, .connections, .thisPhone])
        XCTAssertEqual(YourMarcelRow.rows(.marcel, needsYou: nil).map(\.id), [.lookAndName, .behaviour, .thisPhone])
        XCTAssertEqual(YourMarcelScreen.place(of: .memory), .memory)
    }

    // MARK: What VoiceOver reads

    func testVoiceOverReadsTheMemoryPageGroupByGroup() async {
        let model = MemoryModel(client: memory())
        await model.load()
        var opened: [String] = []

        let found = VoiceOverTree.elements(of: MemoryContent(model: model, back: {}) { opened.append($0) })

        XCTAssertEqual(found.map(\.label), ["Back", "Memory", "Index", "People", "Ben is her brother", "Ann likes tea"])
        XCTAssertTrue(found[1].isHeader && found[3].isHeader, "\(found)")
        XCTAssertTrue(found[2].isButton && found[4].isButton && found[5].isButton, "\(found)")
        found[5].activate()
        XCTAssertEqual(opened, [tea.name])
    }

    func testVoiceOverReadsTheNoteWhereAndWhenItWasLearnedAndForgetThis() async {
        let model = MemoryModel(client: memory())
        await model.open(tea.name)
        var shown: [MemoryNote] = []

        let found = VoiceOverTree.elements(of: VStack {
            NoteContent(model: model, name: tea.name, back: {}) { shown.append($0) }
            NoteButtons(model: model) {}
        })

        let learnedAt = tea.learned!.at!.formatted(Date.FormatStyle(date: .abbreviated, time: .omitted))
        XCTAssertEqual(found.map(\.label), ["Back", "Ann likes tea", "With milk, no sugar.", "Learned, In the conversation",
                                            "When, \(learnedAt)", "Show in the conversation", "Forget this"])
        XCTAssertTrue(found[1].isHeader, "\(found)")
        found[5].activate()
        XCTAssertEqual(shown, [tea])
    }

    /// A note from before the marks, or from a side chat, has no way back to the conversation.
    func testANoteWithoutAPlaceInTheConversationHasNoWayThere() async {
        let side = MemoryNote(name: "trip.md", line: "Flies Friday", text: "Flies Friday",
                              learned: .init(messageId: "s.1", at: nil), sideChatId: "side-1")
        let model = MemoryModel(client: MemoryInTheApp(notes: [ben, side]))
        await model.open(ben.name)
        await model.open(side.name)

        let before = VoiceOverTree.elements(of: NoteContent(model: model, name: ben.name, back: {}) { _ in })
        let fromTheSide = VoiceOverTree.elements(of: NoteContent(model: model, name: side.name, back: {}) { _ in })

        XCTAssertEqual(before.map(\.label), ["Back", "Ben is her brother", "Ben is her brother."])
        XCTAssertEqual(fromTheSide.map(\.label), ["Back", "Flies Friday", "Learned, In a side chat"])
    }

    func testTheNotesBodyLeavesOutTheLineOnTop() {
        XCTAssertEqual(NoteContent.body(of: tea), "- With milk, no sugar.")
        XCTAssertEqual(NoteContent.body(of: MemoryNote(name: "a", line: "A", text: "\n\n- A\nB")), "B")
        XCTAssertEqual(NoteContent.body(of: ben), "Ben is her brother.")
    }

    // MARK: How it looks

    private struct Screen<Content: View>: View {
        @ViewBuilder var content: Content
        @Environment(\.colorScheme) private var scheme

        var body: some View {
            VStack(alignment: .leading, spacing: 24) { content }
                .padding(ConnectionMetrics.inset)
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .background(Neutral.background(scheme).color)
                .memberAvatar(AvatarLook(code: "axolotl")!)
        }
    }

    func testTheMemoryPageLooks() async {
        let model = MemoryModel(client: memory())
        await model.load()
        Snapshot.assert(Screen { MemoryContent(model: model, back: {}) { _ in } }, named: "Memory",
                        variants: [.light, .dark, .largestText], padding: 0)
    }

    func testOneNoteLooks() async {
        let model = MemoryModel(client: memory())
        await model.open(tea.name)
        Snapshot.assert(Screen {
            NoteContent(model: model, name: tea.name, back: {}) { _ in }
            NoteButtons(model: model) {}
        }
        .environment(\.timeZone, TimeZone(identifier: "UTC")!), named: "MemoryNote",
        variants: [.light, .dark, .largestText], padding: 0)
    }

    func testTheRememberedMarkLooks() {
        let mark = Remembered(id: "m", note: "drinks.md", text: "Ann likes tea")
        Snapshot.assert(Screen {
            MarcelReply(text: "Noted: tea with milk, no sugar.", work: Work(steps: ["write_memory"], started: .distantPast,
                                                                    finished: .distantPast + 4), jobLines: [],
                        remembered: [mark])
                .environment(\.openRememberedNote) { _ in }
        }, named: "RememberedMark", variants: [.light, .dark, .largestText], padding: 0)
    }
}
