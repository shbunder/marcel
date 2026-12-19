import Foundation

/// The waits between two tries, ended by the test instead of the clock.
final class HandPause: @unchecked Sendable {
    private let lock = NSLock()
    private var waits: [Duration] = []
    private var hold: AsyncStream<Void>.Continuation?
    private var stopped = 0

    /// Every wait that was started, in order.
    var asked: [Duration] { lock.withLock { waits } }
    /// How many waits were stopped before they were over.
    var cancelled: Int { lock.withLock { stopped } }

    func wait(_ duration: Duration) async throws {
        let (gate, hold) = AsyncStream<Void>.makeStream()
        lock.withLock {
            waits.append(duration)
            self.hold = hold
        }
        for await _ in gate {}
        if Task.isCancelled { lock.withLock { stopped += 1 } }
        try Task.checkCancellation()
    }

    /// The wait that is going on is over.
    func isOver() { lock.withLock { hold }?.finish() }
}
