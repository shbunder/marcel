import Foundation
import MarcelCore

/// A transport the test drives by hand: it records what was sent, and the test says each piece of the reply.
final class HandTransport: ChatTransport, @unchecked Sendable {
    struct Broke: Error {}

    private let lock = NSLock()
    private var texts: [String] = []
    private var reply: AsyncThrowingStream<String, Error>.Continuation?

    /// Every text sent, in order.
    var sent: [String] { lock.withLock { texts } }

    func send(_ text: String) -> AsyncThrowingStream<String, Error> {
        let (stream, continuation) = AsyncThrowingStream<String, Error>.makeStream()
        lock.withLock {
            texts.append(text)
            reply = continuation
        }
        return stream
    }

    /// The next piece of the reply arrives.
    func say(_ piece: String) { lock.withLock { reply }?.yield(piece) }

    /// The reply is complete.
    func finish() { lock.withLock { reply }?.finish() }

    /// The reply stops with an error.
    func breakOff() { lock.withLock { reply }?.finish(throwing: Broke()) }
}
