import MarcelCore
import XCTest

@testable import MarcelChat

/// The photos and files in the message box (MAR-242): added with the plus, taken out with the cross, sent with the
/// words, shown in the member's own message, and kept with it when it could not be sent.
@MainActor
final class AttachmentsInChatTests: XCTestCase {
    private var transport: HandTransport!
    private var unsent: MemoryUnsentStore!
    private var model: ChatModel!
    private let photo = Attachment(id: "p", mediaType: "image/jpeg", data: Data([0xFF, 0xD8, 0xFF]))
    private let scan = Attachment(id: "s", mediaType: "application/pdf", data: Data("%PDF-".utf8), name: "Scan")

    override func setUp() async throws {
        transport = HandTransport()
        unsent = MemoryUnsentStore()
        model = ChatModel(transport: transport, unsent: unsent)
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    func testAddedPhotosAndFilesWaitInTheMessageBox() {
        model.add(photo)
        model.add(scan)

        XCTAssertEqual(model.attachments, [photo, scan])
        XCTAssertNil(model.attachmentProblem)
    }

    func testTheCrossTakesOneOut() {
        model.add(photo)
        model.add(scan)

        model.remove("p")

        XCTAssertEqual(model.attachments, [scan])
    }

    func testAPhotoAloneCanBeSent() {
        XCTAssertFalse(model.canSend)

        model.add(photo)

        XCTAssertTrue(model.canSend)
    }

    func testTheyGoWithTheWordsAndShowInTheMembersMessage() async {
        model.draft = "What does this say?"
        model.add(photo)
        model.add(scan)

        model.send()
        await until("sent") { transport.sentAttachments.count == 1 }

        XCTAssertEqual(transport.sent, ["What does this say?"])
        XCTAssertEqual(transport.sentAttachments, [[photo, scan]])
        XCTAssertEqual(model.messages.last?.attachments, [photo, scan])
        XCTAssertEqual(model.attachments, [])
        XCTAssertEqual(model.draft, "")
    }

    func testAMessageThatCouldNotBeSentKeepsThemForTryAgain() async {
        model.draft = "Look"
        model.add(photo)
        model.send()
        await until("sent") { transport.sentAttachments.count == 1 }

        transport.breakOff(TransportError.unreachable)
        await until("kept") { model.unsent.count == 1 }

        XCTAssertEqual(model.unsent.first?.attachments, [photo])
        XCTAssertEqual(unsent.load().first?.attachments, [photo])
        model.tryAgain(model.unsent[0].id)
        await until("sent again") { transport.sentAttachments.count == 2 }
        XCTAssertEqual(transport.sentAttachments.last, [photo])
    }

    func testOneTheBackendWouldRefuseIsNotAddedAndSaysWhy() {
        model.add(Attachment(mediaType: "application/zip", data: Data([1])))

        XCTAssertEqual(model.attachments, [])
        XCTAssertEqual(model.attachmentProblem, Attachment.unknownKind)

        model.add(Attachment(mediaType: "image/jpeg", data: Data(count: Attachment.largest + 1)))
        XCTAssertEqual(model.attachmentProblem, Attachment.tooLarge)

        model.add(photo)
        XCTAssertNil(model.attachmentProblem)
    }

    func testNoMoreThanTheBackendTakesInOneMessage() {
        for number in 0..<Attachment.most { model.add(Attachment(id: "\(number)", mediaType: "image/png", data: Data())) }

        model.add(photo)

        XCTAssertEqual(model.attachments.count, Attachment.most)
        XCTAssertEqual(model.attachmentProblem, Attachment.tooMany)
    }

    func testTheBackendsRefusalIsShownInItsOwnWords() async {
        model.add(photo)
        model.send()
        await until("sent") { transport.sentAttachments.count == 1 }

        transport.breakOff(TransportError.notTaken("This file is larger than 5 MB."))
        await until("kept") { model.unsent.count == 1 }

        XCTAssertEqual(model.unsent.first?.reason, "This file is larger than 5 MB.")
        // Sending it again cannot help: the sentence itself shows, with no "Try again".
        XCTAssertEqual(model.unsent.first?.canTryAgain, false)
        XCTAssertEqual(FailureLine(model.unsent[0]).sentence, "This file is larger than 5 MB.")
    }

    func testAPhotoTheBackendKeepsIsFetchedOnceByItsAddress() async {
        let kept = Attachment(id: "m1.1", mediaType: "image/jpeg", address: "/files/inbox/abc.jpg")
        transport.stored = ["/files/inbox/abc.jpg": Data([7, 7])]

        let first = await model.bytes(of: kept)
        let second = await model.bytes(of: kept)

        XCTAssertEqual(first, Data([7, 7]))
        XCTAssertEqual(second, Data([7, 7]))
        XCTAssertEqual(transport.fetchedAddresses, ["/files/inbox/abc.jpg"])
    }

    func testAPhotoStillOnThePhoneIsShownFromItsOwnBytes() async {
        let bytes = await model.bytes(of: photo)

        XCTAssertEqual(bytes, photo.data)
        XCTAssertEqual(transport.fetchedAddresses, [])
    }

    func testVoiceOverSaysWhatWentWithTheMessage() {
        XCTAssertEqual(UserBubble.said("Look", []), "You said: Look")
        XCTAssertEqual(UserBubble.said("What does this say?", [photo, scan]), "You said: What does this say?, with Photo and Scan")
        XCTAssertEqual(UserBubble.said("", [scan]), "You sent Scan")
    }
}
