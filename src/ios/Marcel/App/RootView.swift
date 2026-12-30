import MarcelChat
import MarcelCore
import MarcelWelcome
import PixelKit
import SwiftUI
import UIKit

/// The welcome screen until the phone is paired, then "Create your Marcel" for a member who has no avatar yet, then the
/// conversation. No tab bar. While paired, the Face ID lock
/// covers everything (`AppLock`). The conversation is loaded from the backend on start and whenever the app comes
/// back from the background; when the backend no longer knows this phone, the app forgets the pairing and shows the
/// welcome screen again with the reason, keeping the member's unsent messages (MAR-205).
struct RootView: View {
    private let start: AppStart
    private let notifications: Notifications?
    @State private var phone: PhoneModel
    @State private var lock: AppLock
    /// Face ID and notifications, for "This phone" (PROFILE-1).
    @State private var settings: PhoneSettings
    /// Marcel in the Dynamic Island and on the lock screen (MAR-372).
    @State private var island: IslandModel
    /// The app went to the background since the island last started: coming back starts it anew.
    @State private var wasAway = false
    @State private var saidFirst = false
    @Environment(\.scenePhase) private var scenePhase

    init(start: AppStart, notifications: Notifications? = nil) {
        self.start = start
        self.notifications = notifications
        let lock = AppLock()
        if !start.locks { lock.signedIn() }
        _lock = State(initialValue: lock)
        let island = IslandModel(on: IslandSwitch.on,
                                 activities: start.island == nil ? NoLiveActivities() : LiveIsland.shared,
                                 keep: { IslandSwitch.on = $0 })
        _island = State(initialValue: island)
        let phone = PhoneModel(pairing: start.pairing, unsent: start.unsent, creates: start.creates,
                                                transport: start.transport, connections: start.connections,
                                                assistant: start.assistant, sideChats: start.sideChats,
                                                sideTransport: start.sideTransport, sideUnsent: start.sideUnsent,
                                                disconnecting: start.disconnecting)
        _phone = State(initialValue: phone)
        _settings = State(initialValue: PhoneSettings(faceID: lock.enabled, lock: { lock.enabled = $0 },
                                                      notifications: { await Notifications.shown() },
                                                      openNotifications: Notifications.openSettings,
                                                      island: island.on, switchIsland: { now in
            guard let chat = phone.member?.chat else { return }
            Task { await island.turn(on: now, showing: chat.island) }
        }))
    }

    var body: some View {
        screen
            // Face ID in a window above everything, sheets included.
            .appLock(lock, paired: phone.member != nil)
            // The one place the member's avatar and its colours are set; every screen reads them.
            .memberAvatar(phone.avatar)
            // Whichever screen shows and whichever request found out.
            .onChange(of: phone.signedOut) { _, out in if out { phone.refused() } }
            .onChange(of: scenePhase) { _, now in
                if now == .active { notifications?.cleared() }
                phone.scene(now)
            }
            .onChange(of: scenePhase) { _, now in if now == .active { takeShared() } }
            .onChange(of: scenePhase) { _, now in reopened(now) }
            // Disconnected, here or because the backend no longer knows the phone: nothing stays on the lock screen.
            .onChange(of: phone.member == nil) { _, gone in if gone { Task { await island.gone() } } }
    }

    @ViewBuilder private var screen: some View {
        if let member = phone.member {
            if let create = member.create {
                CreateMarcelScreen(create: create) { member.created() }
            } else {
                ChatScreen(model: member.chat, phone: member.backend, connections: member.connections,
                           yours: member.yours, settings: settings, showsYourMarcel: start.showsYourMarcel,
                           sides: member.sides,
                           disconnect: { Task { await phone.disconnect() } })
                    .task { takeShared() }
                    .task { await begin(member) }
                    .onChange(of: member.chat.island) { _, now in Task { await island.show(now) } }
            }
        } else {
            WelcomeView(note: note, pair: pair)
                .task {
                    guard let link = start.pairingLink else { return }
                    try? await pair(link)
                }
        }
    }

    /// What "Ask Marcel" in another app's share sheet left (MAR-233), for the message box: taken when the conversation
    /// shows and whenever the app comes to the front while it does. Until then it stays in the tray, so a share made
    /// before pairing, or with the app closed before it got there, is not lost.
    private func takeShared() {
        guard let member = phone.member, member.create == nil, let tray = ShareTray.shared else { return }
        AskInbox.shared.take(from: tray)
    }

    /// Why the welcome screen shows on a phone that was paired.
    private var note: String? {
        if phone.noLongerConnected { return WelcomeView.noLongerConnected }
        return phone.serverNotTold ? WelcomeView.serverNotTold : nil
    }

    /// Each time the app comes back to the front with the conversation, the island starts anew, so Apple's eight hours
    /// start again (MAR-372).
    private func reopened(_ now: ScenePhase) {
        if now == .background { wasAway = true }
        guard now == .active, wasAway, let member = phone.member, member.create == nil else { return }
        wasAway = false
        Task { await island.opened(member.chat.island) }
    }

    private func begin(_ member: MemberModel) async {
        let chat = member.chat
        if let backend = start.island?(member.backend) {
            island.backend = backend
            LiveIsland.shared.use(backend)
        }
        await island.opened(chat.island)
        // Something announced while the app is open (a job's note) shows at once.
        notifications?.arrived = { Task { await chat.reload() } }
        await chat.reload()
        if let first = start.firstMessage, !saidFirst {
            saidFirst = true
            chat.draft = first
            chat.send()
        }
        // iOS's question about notifications comes after the first message Marcel answers, and holds nothing up
        // (MAR-208).
        if let push = start.push, let notifications {
            notifications.use(push(member.backend), standIn: start.pushAddress)
            chat.ask(notifications)
        }
    }

    private func pair(_ text: String) async throws {
        try await phone.pair(text)
        // No lock straight after signing in.
        lock.signedIn()
    }
}

/// The switch under "This phone" for Marcel in the Dynamic Island (MAR-372), kept on the phone. On until turned off.
enum IslandSwitch {
    private static let key = "marcel.island" // not shown: a UserDefaults key

    static var on: Bool {
        get { UserDefaults.standard.object(forKey: key) as? Bool ?? true }
        set { UserDefaults.standard.set(newValue, forKey: key) }
    }
}
