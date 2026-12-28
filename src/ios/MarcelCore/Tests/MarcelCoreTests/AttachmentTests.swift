import Foundation
import XCTest

@testable import MarcelCore

/// A photo or a file the member sends with a message (MAR-242): how it goes to marcel-agent, how it comes back in the
/// conversation, how it is fetched, and how it is kept on the phone while the message waits to be sent.
final class AttachmentTests: XCTestCase {
    private var server: StubServer!
    private var transport: BackendTransport!
    private let photo = Attachment(id: "p", mediaType: "image/jpeg", data: Data([0xFF, 0xD8, 0xFF, 0x01]))
    private let pdf = Attachment(id: "d", mediaType: "application/pdf", data: Data("%PDF-1.7".utf8), name: "Scan")

    override func setUp() {
        server = StubServer()
        let tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        transport = BackendTransport(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                                     session: server.session, retryDelays: [.zero])
    }

    private func turn(_ stream: AsyncThrowingStream<TurnUpdate, Error>) async -> Error? {
        do {
            for try await _ in stream {}
            return nil
        } catch {
            return error
        }
    }

    // MARK: Sending

    func testAPhotoAndAFileGoAsPartsAfterTheWords() async throws {
        server.on("POST /agent") { _ in .stream("data: {\"type\":\"RUN_FINISHED\"}") }

        _ = await turn(transport.send("What does this say?", attachments: [photo, pdf], id: "m1", earlier: []))

        let body = try XCTUnwrap(server.requests.first?.json)
        let message = try XCTUnwrap((body["messages"] as? [[String: Any]])?.first)
        let parts = try XCTUnwrap(message["content"] as? [[String: Any]])
        XCTAssertEqual(parts.map { $0["type"] as? String }, ["text", "image", "document"])
        XCTAssertEqual(parts[0]["text"] as? String, "What does this say?")
        let source = try XCTUnwrap(parts[1]["source"] as? [String: Any])
        XCTAssertEqual(source["type"] as? String, "data")
        XCTAssertEqual(source["mimeType"] as? String, "image/jpeg")
        XCTAssertEqual(source["value"] as? String, Data([0xFF, 0xD8, 0xFF, 0x01]).base64EncodedString())
        XCTAssertEqual((parts[2]["source"] as? [String: Any])?["mimeType"] as? String, "application/pdf")
    }

    func testAMessageWithoutWordsCarriesOnlyItsFiles() async throws {
        server.on("POST /agent") { _ in .stream("data: {\"type\":\"RUN_FINISHED\"}") }

        _ = await turn(transport.send("", attachments: [photo], id: "m1", earlier: []))

        let message = try XCTUnwrap((server.requests.first?.json?["messages"] as? [[String: Any]])?.first)
        XCTAssertEqual((message["content"] as? [[String: Any]])?.map { $0["type"] as? String }, ["image"])
    }

    func testWordsAloneStillGoAsAString() async throws {
        server.on("POST /agent") { _ in .stream("data: {\"type\":\"RUN_FINISHED\"}") }

        _ = await turn(transport.send("Hello", attachments: [], id: "m1", earlier: []))

        let message = try XCTUnwrap((server.requests.first?.json?["messages"] as? [[String: Any]])?.first)
        XCTAssertEqual(message["content"] as? String, "Hello")
    }

    func testARefusalIsToldInTheBackendsOwnWords() async {
        server.on("POST /agent") { _ in .status(415, #"{"detail": "Marcel takes photos and PDF files."}"#) }

        let error = await turn(transport.send("Look", attachments: [photo], id: "m1", earlier: []))

        XCTAssertEqual(error as? TransportError, .notTaken("Marcel takes photos and PDF files."))
        XCTAssertEqual((error as? TransportError)?.sentence(assistant: "Juno"), "Marcel takes photos and PDF files.")
    }

    func testARefusalWithoutWordsGivesItsStatus() async {
        server.on("POST /agent") { _ in .status(413) }

        let error = await turn(transport.send("Look", attachments: [photo], id: "m1", earlier: []))

        XCTAssertEqual(error as? TransportError, .refused(413))
    }

    // MARK: Coming back

    func testTheConversationGivesThemBackByAddress() throws {
        let data = Data("""
        {"messages": [{"id": "m1", "role": "user", "content": [
            {"type": "text", "text": "What does this say?"},
            {"type": "image", "source": {"type": "url", "value": "/files/inbox/abc.jpg", "mimeType": "image/jpeg"}},
            {"type": "document", "source": {"type": "url", "value": "/files/inbox/def.pdf", "mimeType": "application/pdf"}}
        ]}], "times": {}, "running": false}
        """.utf8)

        let message = try XCTUnwrap(ConversationHistory.messages(from: data).first)

        XCTAssertEqual(message.text, "What does this say?")
        XCTAssertEqual(message.attachments.map(\.address), ["/files/inbox/abc.jpg", "/files/inbox/def.pdf"])
        XCTAssertEqual(message.attachments.map(\.mediaType), ["image/jpeg", "application/pdf"])
        XCTAssertEqual(message.attachments.map(\.isPhoto), [true, false])
        // The same ids on every load, so a picture once fetched is not fetched again.
        XCTAssertEqual(message.attachments.map(\.id), ["m1.1", "m1.2"])
    }

    func testATurnThatRepeatsTheMessageGivesItsFilesToo() {
        let line = """
        data: {"type":"RUN_STARTED","runId":"r","input":{"messages":[{"id":"m1","role":"user","content":[\
        {"type":"text","text":"Look"},{"type":"image","source":{"type":"data","value":"/9j/","mimeType":"image/jpeg"}}]}]}}
        """

        guard case .runStarted(_, let asked)? = AGUIEvent(line: line) else { return XCTFail("no start") }

        XCTAssertEqual(asked?.text, "Look")
        XCTAssertEqual(asked?.attachments.map(\.mediaType), ["image/jpeg"])
    }

    func testAPhotoIsFetchedFromTheMembersInboxWithTheToken() async throws {
        server.on("GET /files/inbox/abc.jpg") { _ in StubServer.Answer(status: 200, pieces: [Data([1, 2, 3])]) }

        let bytes = try await transport.attachment(at: "/files/inbox/abc.jpg")

        XCTAssertEqual(bytes, Data([1, 2, 3]))
        XCTAssertEqual(server.requests.first?.headers["Authorization"], "Bearer the-app-token")
    }

    func testNoOtherAddressIsFetched() async {
        for address in ["https://elsewhere.example/x.jpg", "/conversation", "/files/inbox/../../family.json"] {
            do {
                _ = try await transport.attachment(at: address)
                XCTFail("fetched \(address)")
            } catch {
                XCTAssertEqual(error as? TransportError, .refused(404))
            }
        }
        XCTAssertTrue(server.requests.isEmpty)
    }

    // MARK: Checked on the phone

    func testWhatTheBackendWouldRefuseIsKnownBeforeSending() {
        XCTAssertNil(photo.refusal)
        XCTAssertNil(pdf.refusal)
        XCTAssertEqual(Attachment(mediaType: "application/zip", data: Data()).refusal, Attachment.unknownKind)
        let large = Attachment(mediaType: "application/pdf", data: Data(count: Attachment.largest + 1))
        XCTAssertEqual(large.refusal, Attachment.tooLarge)
    }

    func testATitleForEach() {
        XCTAssertEqual(photo.title, "Photo")
        XCTAssertEqual(pdf.title, "Scan")
        XCTAssertEqual(Attachment(mediaType: "application/pdf").title, "PDF document")
    }

    // MARK: Kept while unsent

    func testAnUnsentMessageKeepsItsFilesAcrossALaunchOutsideUserDefaults() throws {
        let suite = "marcel.tests.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let message = UnsentMessage(id: "1", text: "Look", reason: "Out of reach.", attachments: [photo, pdf])

        UserDefaultsUnsentStore(defaults: defaults, folder: folder).save([message])

        XCTAssertEqual(UserDefaultsUnsentStore(defaults: defaults, folder: folder).load(), [message])
        let kept = try XCTUnwrap(defaults.data(forKey: UserDefaultsUnsentStore.key))
        XCTAssertFalse(String(decoding: kept, as: UTF8.self).contains(photo.data!.base64EncodedString()))
    }

    func testTheFilesGoWhenTheMessageDoes() throws {
        let suite = "marcel.tests.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let folder = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let store = UserDefaultsUnsentStore(defaults: defaults, folder: folder)
        store.save([UnsentMessage(id: "1", text: "Look", reason: "Out of reach.", attachments: [photo])])

        store.save([])

        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path(percentEncoded: false)), [])
    }
}
