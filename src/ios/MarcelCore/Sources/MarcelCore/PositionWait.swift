import Foundation

/// The wait for the phone's position (MAR-125): how long the app waits for a place before it answers "could not tell".
///
/// Plain rules, no iOS in them, so tests drive them with fake times:
/// - Nothing asked of the member: 10 seconds, as before.
/// - iOS's "Allow Marcel to use your location?" is on screen: up to two minutes from when it came up, so the member
///   may take their time. Allowing it in time gives the place.
/// - Once that question is closed: 10 seconds more for the place.
/// - The place never comes later than 130 seconds from the start, whatever iOS does. The town's name may take
///   3 seconds more (PhoneLocator), so the whole answer may take about 133 seconds.
///
/// Thread-safe: iOS reports on its own threads, and the answer is read from another one.
public final class PositionWait<Fix: Sendable>: @unchecked Sendable {
    /// What the wait ended with.
    public enum Outcome: Sendable {
        case fix(Fix)
        case refused
        case nothing
    }

    /// What iOS tells the wait.
    public enum Report: Sendable {
        /// iOS's question is on screen (`true`) or has been answered (`false`).
        case questionOpen(Bool)
        case refused
        case fix(Fix)
    }

    /// Time to wait for a place when nobody is asked anything.
    public static var patience: Duration { .seconds(10) }
    /// Time to wait while iOS's question is on screen.
    public static var questionLimit: Duration { .seconds(120) }
    /// The latest the place can come, from the start of the wait. Not the whole answer: the town's name adds up to 3 s.
    public static var hardLimit: Duration { .seconds(130) }

    private let lock = NSLock()
    private let start: ContinuousClock.Instant
    private var deadline: ContinuousClock.Instant
    private var questionOpen = false
    private var questionFirstOpened: ContinuousClock.Instant?
    private var result: Outcome?

    public init(now: ContinuousClock.Instant = .now) {
        start = now
        deadline = now.advanced(by: Self.patience)
    }

    /// Records what iOS said at `now`. A place counts only before the deadline.
    public func report(_ report: Report, now: ContinuousClock.Instant = .now) {
        lock.withLock {
            guard result == nil else { return }
            switch report {
            case let .questionOpen(open):
                if open, !questionOpen {
                    questionOpen = true
                    let opened = questionFirstOpened ?? now
                    questionFirstOpened = opened
                    setDeadline(opened.advanced(by: Self.questionLimit))
                } else if !open, questionOpen {
                    questionOpen = false
                    setDeadline(now.advanced(by: Self.patience))
                }
            case .refused:
                result = .refused
            case let .fix(fix):
                if now < deadline { result = .fix(fix) }
            }
        }
    }

    /// The wait's end, once there is one; nil while it still waits. Past the deadline it ends with nothing.
    public func outcome(now: ContinuousClock.Instant = .now) -> Outcome? {
        lock.withLock {
            if let result { return result }
            if now >= deadline {
                result = .nothing
                return result
            }
            return nil
        }
    }

    /// The position stopped coming in for good (iOS gave up, or stopped updates): ends with nothing.
    public func finish() {
        lock.withLock { if result == nil { result = .nothing } }
    }

    /// The deadline, never later than the hard limit from the start.
    private func setDeadline(_ wanted: ContinuousClock.Instant) {
        let latest = start.advanced(by: Self.hardLimit)
        deadline = wanted < latest ? wanted : latest
    }
}
