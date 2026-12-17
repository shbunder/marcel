import MarcelChat
import MarcelCore
import MarcelWelcome
import PixelKit
import SwiftUI

/// The welcome screen until the phone is paired, then "Create your Marcel" for a member who has no avatar yet, then the
/// conversation. No tab bar. While paired, the Face ID lock
/// covers everything (`AppLock`). The conversation is loaded from the backend on start and whenever the app comes
/// back from the background; when the backend no longer knows this phone, the app forgets it and shows the welcome
/// screen again.
struct RootView: View {
    private let start: AppStart
    private let notifications: Notifications?
    @State private var phone: PhoneModel
    @State private var lock: AppLock
    @State private var saidFirst = false
    @Environment(\.scenePhase) private var scenePhase

    init(start: AppStart, notifications: Notifications? = nil) {
        self.start = start
        self.notifications = notifications
        let lock = AppLock()
        if !start.locks { lock.signedIn() }
        _lock = State(initialValue: lock)
        _phone = State(initialValue: PhoneModel(pairing: start.pairing, unsent: start.unsent, creates: start.creates,
                                                transport: start.transport, connections: start.connections,
                                                assistant: start.assistant))
    }

    var body: some View {
        screen
            // Face ID in a window above everything, sheets included.
            .appLock(lock, paired: phone.member != nil)
            // The one place the member's avatar and its colours are set; every screen reads them.
            .memberAvatar(phone.avatar)
            // Whichever screen shows and whichever request found out.
            .onChange(of: phone.signedOut) { _, out in if out { phone.forget() } }
            .onChange(of: scenePhase) { before, now in
                if now == .active { notifications?.cleared() }
                let chat = phone.member?.chat
                // Closing the connection tells the backend nobody is watching, so it announces the reply (PUSH-1).
                if now == .background { chat?.wentAway() }
                guard now == .active, before == .background, let chat else { return }
                Task { await chat.reload() }
            }
    }

    @ViewBuilder private var screen: some View {
        if let member = phone.member {
            if let create = member.create {
                CreateMarcelScreen(create: create) { member.created() }
            } else {
                ChatScreen(model: member.chat, phone: member.backend, connections: member.connections,
                           yours: member.yours, showsSheet: start.showsSheet, disconnect: phone.forget)
                    .task { await begin(member) }
            }
        } else {
            WelcomeView(pair: pair)
                .task {
                    guard let link = start.pairingLink else { return }
                    try? await pair(link)
                }
        }
    }

    private func begin(_ member: MemberModel) async {
        let chat = member.chat
        // Something announced while the app is open (a job's note) shows at once.
        notifications?.arrived = { Task { await chat.reload() } }
        if let push = start.push { await notifications?.start(push(member.backend)) }
        await chat.reload()
        guard let first = start.firstMessage, !saidFirst else { return }
        saidFirst = true
        chat.draft = first
        chat.send()
    }

    private func pair(_ text: String) async throws {
        try await phone.pair(text)
        // No lock straight after signing in.
        lock.signedIn()
    }
}
