import Foundation
import XCTest

@testable import MarcelCore

/// How long the phone's copy of a very long conversation takes to open and to fill (MAR-298).
final class LongConversationTests: XCTestCase {
    private static let messages = 5_000
    private var folder: URL!
    private let paired = PairedBackend(address: URL(string: "https://marcel.example.org")!,
                                       pairedAt: Date(timeIntervalSince1970: 1_000))

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appending(path: "marcel-long-\(UUID().uuidString)")
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    /// A conversation as long as `messages`, each about as long as a reply of a few sentences.
    private func server() -> PagingServer {
        let server = PagingServer(pageSize: BackendTransport.shownMessages)
        server.text = { id in String(repeating: "Marcel says something worth reading in message \(id). ", count: 6) }
        server.say(1...Self.messages)
        return server
    }

    private func seconds(_ work: () async throws -> Void) async rethrows -> Double {
        let start = ContinuousClock.now
        try await work()
        let took = ContinuousClock.now - start
        return Double(took.components.seconds) + Double(took.components.attoseconds) / 1e18
    }

    func testAVeryLongConversationIsFilledAndOpenedQuickly() async throws {
        let server = server()
        let filling = KeepingTransport(server, copy: ConversationCopyFile(folder: folder, paired: paired))
        let fill = try await seconds {
            _ = try await filling.conversation()
            await filling.filled()
        }

        var held: Conversation?
        let open = await seconds { held = KeepingTransport(server, copy: ConversationCopyFile(folder: folder, paired: paired)).held() }

        let file = ConversationCopyFile(folder: folder, paired: paired)
        let copy = try XCTUnwrap(file.load())
        let save = await seconds { file.save(copy) }
        let size = try FileManager.default.attributesOfItem(atPath: folder.appending(path: "conversation.json").path)[.size]
        print("MAR-298: \(Self.messages) messages, file \(size ?? 0) bytes, fill \(fill) s, "
              + "one save \(save) s, open \(open) s")
        XCTAssertEqual(held?.messages.last?.id, String(Self.messages))
    }
}
