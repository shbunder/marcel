import ActivityKit
import Foundation
import MarcelChat
import MarcelCore

/// Marcel in the Dynamic Island and on the lock screen (MAR-372), with Apple's ActivityKit. `IslandModel` (MarcelChat)
/// decides when to start, change and end it; this does it, and hands marcel-agent the two tokens Apple gives: one per
/// activity, to change it by push while the app is closed, and one to start a new activity by push after Apple's eight
/// hours. Watched from the app's launch, also a launch in the background, so an activity marcel-agent started gives its
/// token at once. What it draws is in the widget extension (`MarcelIslandWidget`).
@MainActor
final class LiveIsland: LiveActivities {
    static let shared = LiveIsland()

    private var backend: BackendIsland?
    /// The newest tokens, kept until there is a backend to give them to, and given again after the switch was off.
    private var updateToken: Data?
    private var startToken: Data?
    private var watched: Set<String> = []
    private var watching = false

    /// iOS lets Marcel show one: the member can switch Live Activities off for Marcel in iOS's settings.
    var allowed: Bool { ActivityAuthorizationInfo().areActivitiesEnabled }

    /// An app built from Xcode is reached at Apple's test address; one from TestFlight or the App Store is not.
    private static var sandbox: Bool {
        #if DEBUG
        true
        #else
        false
        #endif
    }

    /// Marcel Test is built without Apple's push service (MAR-356): its island changes only while it is open.
    private static var pushType: PushType? {
        #if MARCEL_TEST
        nil
        #else
        .token
        #endif
    }

    /// At every launch: the activities that run, those marcel-agent starts, and the token that starts one.
    func watch() {
        guard !watching, Self.pushType != nil else { return }
        watching = true
        for activity in Activity<MarcelIsland>.activities { watch(activity) }
        Task { [weak self] in
            for await activity in Activity<MarcelIsland>.activityUpdates { self?.watch(activity) }
        }
        Task { [weak self] in
            for await token in Activity<MarcelIsland>.pushToStartTokenUpdates {
                self?.startToken = token
                self?.give(start: token)
            }
        }
    }

    /// Where the tokens go, once the phone is paired. What came before is given now.
    func use(_ backend: BackendIsland) {
        self.backend = backend
        give(update: updateToken, start: startToken)
    }

    func start(_ state: MarcelIsland.ContentState) async {
        await endAll()
        do {
            let activity = try Activity.request(attributes: MarcelIsland(),
                                                content: ActivityContent(state: state, staleDate: nil),
                                                pushType: Self.pushType)
            watch(activity)
        } catch {
            // iOS refused (switched off, too many at once): the app works on without the island.
            return
        }
        // The switch may have taken the start token from the server: it is given again.
        if let startToken { give(start: startToken) }
    }

    func update(_ state: MarcelIsland.ContentState) async {
        for activity in Activity<MarcelIsland>.activities {
            await activity.update(ActivityContent(state: state, staleDate: nil))
        }
    }

    func endAll() async {
        for activity in Activity<MarcelIsland>.activities {
            await activity.end(nil, dismissalPolicy: .immediate)
        }
    }

    private func watch(_ activity: Activity<MarcelIsland>) {
        guard Self.pushType != nil, watched.insert(activity.id).inserted else { return }
        Task { [weak self] in
            for await token in activity.pushTokenUpdates {
                self?.updateToken = token
                self?.give(update: token)
            }
        }
    }

    private func give(update: Data? = nil, start: Data? = nil) {
        guard let backend, update != nil || start != nil else { return }
        Task { try? await backend.give(update: update, start: start, sandbox: Self.sandbox) }
    }
}
