import SwiftUI

@main
struct MarcelApp: App {
    @UIApplicationDelegateAdaptor private var notifications: Notifications
    private let start = AppStart.current

    init() {
        // At every launch, also one in the background: an island marcel-agent started by push gives its token at once,
        // so it can be changed while the app stays closed (MAR-372).
        if let island = start.island {
            LiveIsland.shared.watch()
            if let backend = start.pairing.backend { LiveIsland.shared.use(island(backend)) }
        }
    }

    var body: some Scene {
        WindowGroup {
            RootView(start: start, notifications: notifications)
        }
    }
}
