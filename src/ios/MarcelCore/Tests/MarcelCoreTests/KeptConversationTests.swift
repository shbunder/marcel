import Foundation
import XCTest

@testable import MarcelCore

/// The phone keeps the member's whole conversation, a copy of the home server's (MAR-141, ADR-026).
final class KeptConversationTests: XCTestCase {
    private var server: PagingServer!
    private var folder: URL!
    private let paired = PairedBackend(address: URL(string: "https://marcel.example.org")!,
                                       pairedAt: Date(timeIntervalSince1970: 1_000))

    override func setUp() {
        server = PagingServer(pageSize: 3)
        folder = FileManager.default.temporaryDirectory.appending(path: "marcel-copy-\(UUID().uuidString)")
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    private func file(_ paired: PairedBackend? = nil) -> ConversationCopyFile {
        ConversationCopyFile(folder: folder, paired: paired ?? self.paired)
    }

    /// The app as it opens: what is on the phone is read from the file.
    private func opened(_ paired: PairedBackend? = nil) -> KeepingTransport {
        KeepingTransport(server, copy: file(paired), pageSize: 3)
    }

    /// Everything the phone can show without the server, oldest first.
    private func onThePhone() async throws -> [String] {
        let wasOffline = server.offline
        server.offline = true
        defer { server.offline = wasOffline }
        let phone = opened()
        guard let held = phone.held() else { return [] }
        var (ids, cursor) = (held.messages.map(\.id), held.older)
        while let before = cursor {
            let page = try await phone.earlier(before: before)
            ids = page.messages.map(\.id) + ids
            cursor = page.older
        }
        return ids
    }

    /// Loads, and waits until the older pages are in too.
    @discardableResult
    private func loaded(_ phone: KeepingTransport) async throws -> Conversation {
        let conversation = try await phone.conversation()
        await phone.filled()
        return conversation
    }

    // MARK: Filling

    func testANewlyPairedPhoneGetsTheWholeConversationWithoutScrolling() async throws {
        server.say(1...10)
        let phone = opened()
        XCTAssertNil(phone.held(), "nothing is on the phone yet")

        let first = try await loaded(phone)

        XCTAssertEqual(first.messages.map(\.id), ["8", "9", "10"], "the newest page shows at once")
        let ids = try await onThePhone()
        XCTAssertEqual(ids, (1...10).map(String.init))
    }

    func testTheClosedAppOpensOnTheNewestMessagesWhileTheServerIsOutOfReach() async throws {
        server.say(1...5)
        try await loaded(opened())
        server.offline = true

        let held = try XCTUnwrap(opened().held())

        XCTAssertEqual(held.messages, server.rows.suffix(3), "every field of a message is kept")
        XCTAssertFalse(held.running)
        XCTAssertNotNil(held.older)
    }

    func testScrollingUpAsksTheServerForNothingThePhoneHas() async throws {
        server.say(1...7)
        let phone = opened()
        let first = try await loaded(phone)
        server.forgetRequests()

        let second = try await phone.earlier(before: try XCTUnwrap(first.older))
        let third = try await phone.earlier(before: try XCTUnwrap(second.older))

        XCTAssertEqual(second.messages.map(\.id), ["2", "3", "4"])
        XCTAssertEqual(third.messages.map(\.id), ["1"])
        XCTAssertNil(third.older, "the very first message")
        XCTAssertEqual(server.requests, [])
    }

    func testAFillThatBreaksOffGoesOnAtTheNextLoad() async throws {
        server.say(1...10)
        server.pagesBeforeItBreaks = 1
        try await loaded(opened())
        server.pagesBeforeItBreaks = nil

        try await loaded(opened())

        let ids = try await onThePhone()
        XCTAssertEqual(ids, (1...10).map(String.init))
        XCTAssertEqual(server.requests.filter { $0 == "before 8" }.count, 1, "what it has is not asked again")
    }

    func testOlderMessagesThePhoneMissesAreAskedOfTheServerWhenScrolledTo() async throws {
        server.say(1...6)
        server.pagesBeforeItBreaks = 0
        let phone = opened()
        let first = try await loaded(phone)
        let cursor = try XCTUnwrap(first.older)
        do {
            _ = try await phone.earlier(before: cursor)
            XCTFail("it says that they did not load")
        } catch { XCTAssertEqual(error as? TransportError, .unreachable) }
        server.pagesBeforeItBreaks = nil

        let page = try await phone.earlier(before: cursor)

        XCTAssertEqual(page.messages.map(\.id), ["1", "2", "3"])
        XCTAssertNil(page.older)
    }

    func testAnEmptyConversationIsKeptAsEmpty() async throws {
        let first = try await loaded(opened())
        XCTAssertEqual(first.messages, [])
        XCTAssertNil(first.older)
        XCTAssertEqual(opened().held()?.messages, [])
    }

    // MARK: What is new

    func testWhatWasSaidMeanwhileIsThereOnceAndOnlyWhatIsNewIsAsked() async throws {
        server.say(1...9)
        try await loaded(opened())
        server.say(10...11)
        server.forgetRequests()

        try await loaded(opened())

        XCTAssertEqual(server.requests, ["newest", "after 9 9"])
        let ids = try await onThePhone()
        XCTAssertEqual(ids, (1...11).map(String.init))
    }

    func testWithNothingNewTheChangesAreNotAsked() async throws {
        server.say(1...3)
        try await loaded(opened())
        server.forgetRequests()
        try await loaded(opened())
        XCTAssertEqual(server.requests, ["newest"])
    }

    func testMoreNewMessagesThanOnePageJoinUpWithWhatWasShown() async throws {
        server.say(1...6)
        try await loaded(opened())
        server.say(7...14)

        let phone = opened()
        let now = try await phone.conversation()

        XCTAssertEqual(now.messages.map(\.id), (6...14).map(String.init),
                       "from the last message shown, so the reader keeps their place")
        await phone.filled()
        let ids = try await onThePhone()
        XCTAssertEqual(ids, (1...14).map(String.init), "no gap, and nothing twice")
    }

    func testAGapThatCannotBeFilledNowIsFilledLaterWithoutAskingAllAgain() async throws {
        server.say(1...9)
        try await loaded(opened())
        server.say(10...16)
        server.pagesBeforeItBreaks = 0
        let now = try await loaded(opened())
        XCTAssertEqual(now.messages.map(\.id), ["14", "15", "16"], "never a gap shown as if it were none")
        server.pagesBeforeItBreaks = nil
        server.forgetRequests()

        try await loaded(opened())

        let ids = try await onThePhone()
        XCTAssertEqual(ids, (1...16).map(String.init))
        XCTAssertFalse(server.requests.contains("before 5"), "what the phone still had is not asked again")
    }

    func testWhenTheQuestionForChangesFailsTheNewestPageIsShownAndTheCopyFilledAgain() async throws {
        server.say(1...6)
        try await loaded(opened())
        server.say(7...8)
        server.replace(from: "5", with: ["5b", "6b", "7b", "8b"])
        server.changesFail = .unreachable

        let phone = opened()
        let now = try await phone.conversation()

        XCTAssertEqual(now.messages.map(\.id), ["6b", "7b", "8b"], "what did arrive is shown")
        await phone.filled()
        let ids = try await onThePhone()
        XCTAssertEqual(ids, ["1", "2", "3", "4", "5b", "6b", "7b", "8b"], "nothing of the old copy is left")
    }

    func testWhenThePhoneIsSignedOutTheLoadStillFails() async throws {
        server.say(1...6)
        try await loaded(opened())
        server.say(7...8)
        server.changesFail = .signedOut

        do {
            _ = try await opened().conversation()
            XCTFail("the app is told the phone is signed out")
        } catch { XCTAssertEqual(error as? TransportError, .signedOut) }
    }

    func testAnAnswerTriedAgainOnTheServerReplacesTheOldOne() async throws {
        server.say(1...6)
        try await loaded(opened())
        server.replace(from: "5", with: ["5b", "6b"])

        try await loaded(opened())

        let ids = try await onThePhone()
        XCTAssertEqual(ids, ["1", "2", "3", "4", "5b", "6b"])
    }

    func testMessagesTakenAwayFarBackAreGoneFromThePhone() async throws {
        server.say(1...9)
        try await loaded(opened())
        server.replace(from: "2", with: ["2b", "3b", "4b", "5b", "6b"])

        try await loaded(opened())

        let ids = try await onThePhone()
        XCTAssertEqual(ids, ["1", "2b", "3b", "4b", "5b", "6b"])
    }

    func testAMessageThatCameAndWentMeanwhileCostsNothing() async throws {
        server.say(1...9)
        try await loaded(opened())
        server.say(10...10)
        server.replace(from: "10", with: ["10b"])
        server.forgetRequests()

        try await loaded(opened())

        XCTAssertEqual(server.requests, ["newest", "after 9 9"], "nothing is filled again")
        let ids = try await onThePhone()
        XCTAssertEqual(ids, (1...9).map(String.init) + ["10b"])
    }

    func testARemovalThePhoneCannotPlaceFillsTheCopyAgain() async throws {
        server.say(1...7)
        try await loaded(opened())
        server.removeWithoutNaming("3")

        try await loaded(opened())

        let ids = try await onThePhone()
        XCTAssertEqual(ids, ["1", "2", "4", "5", "6", "7"])
    }

    func testAServerPutBackFromABackupMakesThePhoneDropItsCopy() async throws {
        server.say(1...6)
        try await loaded(opened())
        server.restore(["1", "2", "x3", "x4", "x5", "x6", "x7"])

        try await loaded(opened())

        let ids = try await onThePhone()
        XCTAssertEqual(ids, ["1", "2", "x3", "x4", "x5", "x6", "x7"])
    }

    func testAfterAReplyTheCopyHasTheNewMessagesToo() async throws {
        server.say(1...3)
        let phone = opened()
        try await loaded(phone)
        server.saysWhenSent = 4...5

        for try await _ in phone.send("Four", id: "4", earlier: []) {}
        await phone.settled()

        let ids = try await onThePhone()
        XCTAssertEqual(ids, ["1", "2", "3", "4", "5"])
    }

    func testAMessageThatWaitsForThePhoneIsNotKeptTwice() async throws {
        server.say(1...4)
        server.waiting = WaitingForThePhone(asked: "3", row: "4", reply: Reply())
        let now = try await loaded(opened())
        XCTAssertEqual(now.messages.map(\.id), ["2", "3", "4"], "the chat decides what it shows of it")
        XCTAssertEqual(now.waiting?.asked, "3")

        let ids = try await onThePhone()
        XCTAssertEqual(ids, ["1", "2"], "the phone keeps the message as one it still has to send")
    }

    // MARK: Whose copy, and what becomes of it

    func testTheCopyIsLockedAndLeftOutOfBackups() async throws {
        server.say(1...3)
        try await loaded(opened())

        XCTAssertTrue(ConversationCopyFile.writing.contains(.completeFileProtection))
        let kept = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
        XCTAssertEqual(kept.count, 1)
        for url in [folder!] + kept {
            XCTAssertEqual(try url.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, true,
                           url.lastPathComponent)
        }
    }

    func testAfterDisconnectingTheCopyIsGoneAndALateLoadDoesNotBringItBack() async throws {
        server.say(1...3)
        let phone = opened()
        try await loaded(phone)
        XCTAssertNotNil(opened().held())

        phone.forget()

        XCTAssertNil(opened().held(), "gone at once")
        _ = try? await loaded(phone)
        XCTAssertNil(opened().held(), "also when something was still on its way")
    }

    func testANewPairingNeverSeesTheCopyOfTheOneBefore() async throws {
        server.say(1...3)
        try await loaded(opened())
        var next = paired
        next.pairedAt = Date(timeIntervalSince1970: 2_000)

        XCTAssertNil(opened(next).held())
        XCTAssertNil(opened().held(), "and it is removed, not only passed over")

        try await loaded(opened())
        next = PairedBackend(address: URL(string: "https://other.example.org")!, pairedAt: paired.pairedAt)
        XCTAssertNil(opened(next).held(), "another home server")
    }

    func testAChangedAssistantIsStillTheSamePairing() async throws {
        server.say(1...3)
        try await loaded(opened())
        var renamed = paired
        renamed.assistant = Assistant(name: "Juno")
        XCTAssertNotNil(opened(renamed).held())
    }

    func testADamagedCopyCountsAsNoneAndIsFetchedAgain() async throws {
        server.say(1...7)
        try await loaded(opened())
        let kept = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
        try Data("{\"half".utf8).write(to: try XCTUnwrap(kept.first))

        let phone = opened()
        XCTAssertNil(phone.held())
        try await loaded(phone)

        let ids = try await onThePhone()
        XCTAssertEqual(ids, (1...7).map(String.init))
    }
}

/// A pretend home server with one conversation: pages, change numbers and a restore, as marcel-agent gives them.
final class PagingServer: ConversationServer, @unchecked Sendable {
    private struct Change { var add: Bool; var ids: [String]; var entry: String }

    private let lock = NSRecursiveLock()
    private let pageSize: Int
    private var log: [Change] = []
    private(set) var rows: [ChatMessage] = []
    private var asked: [String] = []
    var offline = false
    /// So many older pages are given, and then the connection breaks.
    var pagesBeforeItBreaks: Int?
    var waiting: WaitingForThePhone?
    var saysWhenSent: ClosedRange<Int>?
    /// The text of each message said from now on.
    var text: (String) -> String = { "Text \($0)" }
    /// The question for what changed fails with this.
    var changesFail: TransportError?

    init(pageSize: Int) { self.pageSize = pageSize }

    var requests: [String] { lock.withLock { asked } }
    func forgetRequests() { lock.withLock { asked = [] } }

    private func row(_ id: String) -> ChatMessage {
        ChatMessage(id: id, author: .marcel, text: text(id), time: Date(timeIntervalSince1970: 1_234.5),
                    work: Work(steps: ["weather"], started: Date(timeIntervalSince1970: 1_230)), jobLines: ["Job \(id)"])
    }

    func say(_ numbers: ClosedRange<Int>) { add(numbers.map(String.init)) }

    private func add(_ ids: [String]) {
        lock.withLock {
            for id in ids {
                rows.append(row(id))
                log.append(Change(add: true, ids: [id], entry: id))
            }
        }
    }

    /// The conversation goes another way from this message on, as when it is tried again.
    func replace(from id: String, with ids: [String]) {
        lock.withLock {
            let at = rows.firstIndex { $0.id == id }!
            for gone in rows[at...] { log.append(Change(add: false, ids: [gone.id], entry: gone.id)) }
            rows.removeSubrange(at...)
            add(ids)
        }
    }

    func removeWithoutNaming(_ id: String) {
        lock.withLock {
            rows.removeAll { $0.id == id }
            log.append(Change(add: false, ids: [], entry: id))
        }
    }

    func restore(_ ids: [String]) {
        lock.withLock { (rows, log) = ([], []); add(ids) }
    }

    private func ask(_ what: String) throws {
        try lock.withLock {
            if offline { throw TransportError.unreachable }
            asked.append(what)
        }
    }

    func conversation() async throws -> Conversation {
        try ask("newest")
        return lock.withLock {
            let start = max(0, rows.count - pageSize)
            return Conversation(messages: Array(rows[start...]), running: false, waiting: waiting,
                                older: start > 0 ? rows[start].id : nil,
                                latest: ConversationMark(number: log.count, entry: log.last?.entry))
        }
    }

    func earlier(before cursor: String) async throws -> Conversation {
        try ask("before \(cursor)")
        return try lock.withLock {
            if let left = pagesBeforeItBreaks {
                if left == 0 { throw TransportError.unreachable }
                pagesBeforeItBreaks = left - 1
            }
            guard let end = rows.firstIndex(where: { $0.id == cursor }) else { return Conversation(messages: [], running: false) }
            let start = max(0, end - pageSize)
            return Conversation(messages: Array(rows[start..<end]), running: false, older: start > 0 ? rows[start].id : nil)
        }
    }

    func changes(after mark: ConversationMark) async throws -> ConversationChanges {
        try ask("after \(mark.number) \(mark.entry ?? "-")")
        if let changesFail { throw changesFail }
        return lock.withLock {
            guard mark.number == 0 || (mark.number <= log.count && log[mark.number - 1].entry == mark.entry) else {
                return ConversationChanges(fits: false)
            }
            return ConversationChanges(fits: true, changes: log[mark.number...].map {
                .init(isAdded: $0.add, entry: $0.entry, messages: $0.ids)
            })
        }
    }

    func has(_ ids: [String]) async throws -> Set<String> { [] }
    func follow() -> AsyncThrowingStream<TurnUpdate, Error> { AsyncThrowingStream { $0.finish() } }
    func seen(_ runId: String) async {}

    func send(_ text: String, attachments: [Attachment], id: String, earlier: [String])
        -> AsyncThrowingStream<TurnUpdate, Error> {
        if let saysWhenSent { say(saysWhenSent) }
        return AsyncThrowingStream { $0.finish() }
    }
}
