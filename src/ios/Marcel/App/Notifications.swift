import MarcelChat
import MarcelCore
import UIKit
import UserNotifications

/// PUSH-1: a reply that ends while the app is closed is announced on the phone ("Marcel · Answered your message.").
/// The app asks iOS once whether it may show notifications, after the first message Marcel answered (MAR-208), then
/// gives marcel-agent the address Apple reaches this phone at. While the app is open, nothing is shown: the member is looking at the reply already. A notification that
/// arrives then (a job the member asked for, JOB-1) loads the conversation again, so its note shows at once.
@MainActor
final class Notifications: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate, NotificationQuestion {
    /// Where the address goes once iOS has given it.
    private var push: BackendPush?
    /// Given instead of Apple's address: a development switch, for a simulator (`AppStart.pushAddress`).
    private var standIn: Data?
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

    /// Marcel Test gets no notifications (MAR-356): it is built without Apple's push service, so it never asks.
    private static var receives: Bool {
        #if MARCEL_TEST
        false
        #else
        true
        #endif
    }

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    /// Where the address goes, before the conversation asks (`ChatModel.ask`).
    func use(_ push: BackendPush, standIn: Data? = nil) {
        self.push = push
        self.standIn = standIn
    }

    func answeredBefore() async -> Bool {
        await UNUserNotificationCenter.current().notificationSettings().authorizationStatus != .notDetermined
    }

    /// Asks iOS for permission the first time, then for this phone's address. Every launch: the address can change.
    func ask() async {
        guard push != nil, Self.receives else { return }
        let allowed = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]))
        guard allowed == true else { return }
        if let standIn, let push {
            try? await push.give(standIn, sandbox: Self.sandbox)
            return
        }
        UIApplication.shared.registerForRemoteNotifications()
    }

    /// The app is open: what it announced is read, so it goes from the lock screen.
    func cleared() {
        UNUserNotificationCenter.current().removeAllDeliveredNotifications()
    }

    /// What "This phone" shows under Notifications (PROFILE-1).
    static func shown() async -> PhoneSettings.Notifications {
        switch await UNUserNotificationCenter.current().notificationSettings().authorizationStatus {
        case .notDetermined: .notAsked
        case .denied: .off
        default: .on
        }
    }

    /// iOS's own settings for Marcel's notifications: only there can the member turn them on or off.
    static func openSettings() {
        guard let url = URL(string: UIApplication.openNotificationSettingsURLString) else { return }
        UIApplication.shared.open(url)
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
