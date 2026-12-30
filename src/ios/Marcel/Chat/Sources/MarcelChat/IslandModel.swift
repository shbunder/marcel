import Foundation
import MarcelCore
import Observation

/// Apple's Live Activities as the app uses them (MAR-372): the app target does it with ActivityKit; tests stand in.
@MainActor
public protocol LiveActivities: AnyObject {
    /// Whether iOS lets Marcel show one now: the member can switch Live Activities off for Marcel in iOS's settings.
    var allowed: Bool { get }
    /// Ends whatever runs and starts a new one showing `state`, so Apple's hours start again.
    func start(_ state: MarcelIsland.ContentState) async
    /// Changes the one that runs.
    func update(_ state: MarcelIsland.ContentState) async
    /// Ends every one, at once.
    func endAll() async
}

/// Marcel in the Dynamic Island and on the lock screen (MAR-372), while the app is open: started each time the app
/// comes to the front with the conversation (so Apple's eight hours start again), changed as Marcel works or waits for
/// an answer, and ended by the switch under "This phone". While the app is closed marcel-agent changes it by push.
/// When iOS does not allow Live Activities for Marcel, nothing happens and nothing breaks.
@MainActor
@Observable
public final class IslandModel {
    /// The switch under "This phone". On unless the member turned it off; kept on the phone.
    public private(set) var on: Bool
    @ObservationIgnored private let activities: any LiveActivities
    @ObservationIgnored private let keep: (Bool) -> Void
    /// Where the server is told that the switch went off. Set once the phone is paired.
    @ObservationIgnored public var backend: BackendIsland?
    /// What the island shows now; nil while none runs.
    @ObservationIgnored public private(set) var shown: MarcelIsland.ContentState?

    public init(on: Bool, activities: any LiveActivities, keep: @escaping (Bool) -> Void = { _ in }) {
        self.on = on
        self.activities = activities
        self.keep = keep
    }

    /// The app came to the front, or the conversation showed: the island starts anew with what Marcel does now.
    public func opened(_ state: MarcelIsland.ContentState) async {
        guard on, activities.allowed else { return }
        shown = state
        await activities.start(state)
    }

    /// What Marcel does, or its name or avatar, changed while the app is open.
    public func show(_ state: MarcelIsland.ContentState) async {
        guard on, activities.allowed, let before = shown, before != state else { return }
        shown = state
        await activities.update(state)
    }

    /// The switch under "This phone". Off ends the island at once and tells the server to send it nothing more; on
    /// starts it with `state`.
    public func turn(on now: Bool, showing state: MarcelIsland.ContentState) async {
        guard now != on else { return }
        on = now
        keep(now)
        if now {
            await opened(state)
        } else {
            shown = nil
            await activities.endAll()
            try? await backend?.forget()
        }
    }

    /// The phone disconnected: nothing of this member stays on the lock screen.
    public func gone() async {
        shown = nil
        backend = nil
        await activities.endAll()
    }
}

/// No Live Activities: for screens and tests that have no phone behind them.
@MainActor
public final class NoLiveActivities: LiveActivities {
    public init() {}
    public var allowed: Bool { false }
    public func start(_ state: MarcelIsland.ContentState) async {}
    public func update(_ state: MarcelIsland.ContentState) async {}
    public func endAll() async {}
}
