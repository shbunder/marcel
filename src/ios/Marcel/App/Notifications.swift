import MarcelCore
import UIKit
import UserNotifications

/// PUSH-1: a reply that ends while the app is closed is announced on the phone ("Marcel · Answered your message.").
/// The app asks iOS once whether it may show notifications, then gives marcel-agent the address Apple reaches this
/// phone at. While the app is open, nothing is shown: the member is looking at the reply already. A notification that
/// arrives then (a job the member asked for, JOB-1) loads the conversation again, so its note shows at once.
@MainActor
final class Notifications: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    /// Where the address goes once iOS has given it.
    private var push: BackendPush?
    /// What to do when a notification arrives while the app is open.
    var arrived: (() -> Void)?

    /// An app built from Xcode is reached at Apple's test address; one from TestFlight or the App Store is not.
    private static var sandbox: Bool {
        #if DEBUG
        true
        #else
        false
        #endif
    }

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    /// Asks iOS for permission the first time, then for this phone's address. Every launch: the address can change.
    func start(_ push: BackendPush) async {
        self.push = push
        let allowed = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]))
        guard allowed == true else { return }
        UIApplication.shared.registerForRemoteNotifications()
    }

    /// The app is open: what it announced is read, so it goes from the lock screen.
    func cleared() {
        UNUserNotificationCenter.current().removeAllDeliveredNotifications()
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken token: Data) {
        guard let push else { return }
        Task { try? await push.give(token, sandbox: Self.sandbox) }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification)
        async -> UNNotificationPresentationOptions {
        await announcedWhileOpen()
        return []
    }

    private func announcedWhileOpen() {
        arrived?()
    }
}
