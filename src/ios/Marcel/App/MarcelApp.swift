import SwiftUI

@main
struct MarcelApp: App {
    @UIApplicationDelegateAdaptor private var notifications: Notifications

    var body: some Scene {
        WindowGroup {
            RootView(start: .current, notifications: notifications)
        }
    }
}
