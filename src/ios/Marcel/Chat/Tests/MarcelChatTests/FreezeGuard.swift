import Foundation

/// Ends the test run when the main thread stops answering (MAR-115). A frozen screen never lets go of the main
/// thread, so XCTest itself would wait for ever and nothing on that thread could report it.
final class FreezeGuard: @unchecked Sendable {
    private let lock = NSLock()
    private var answered = Date()
    private var watching = true

    init(_ test: String, patience: TimeInterval = 20) {
        Thread.detachNewThread { [self] in
            while lock.withLock({ watching }) {
                DispatchQueue.main.async { [self] in lock.withLock { answered = Date() } }
                Thread.sleep(forTimeInterval: 0.25)
                guard lock.withLock({ watching && Date().timeIntervalSince(answered) > patience }) else { continue }
                FileHandle.standardError.write(Data("error: \(test): the screen froze for \(Int(patience)) s\n".utf8))
                _exit(1)
            }
        }
    }

    func stop() { lock.withLock { watching = false } }
}
