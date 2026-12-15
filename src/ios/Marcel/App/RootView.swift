import MarcelChat
import MarcelCore
import MarcelWelcome
import PixelKit
import SwiftUI

/// The welcome screen until the phone is paired, then the conversation. No tab bar. While paired, the Face ID lock
/// covers everything (`AppLock`). The conversation is loaded from the backend on start and whenever the app comes
/// back from the background; when the backend no longer knows this phone, the app forgets it and shows the welcome
/// screen again.
struct RootView: View {
    private let start: AppStart
    private let notifications: Notifications?
    @State private var backend: PairedBackend?
    @State private var chat: ChatModel?
    @State private var connections: ConnectionsModel?
    @State private var lock: AppLock
    @State private var saidFirst = false
    @Environment(\.scenePhase) private var scenePhase

    init(start: AppStart, notifications: Notifications? = nil) {
        self.start = start
        self.notifications = notifications
        let lock = AppLock()
        if !start.locks { lock.signedIn() }
        _lock = State(initialValue: lock)
        let backend = start.pairing.backend
        _backend = State(initialValue: backend)
        _chat = State(initialValue: backend.map { Self.chat(for: $0, start) })
        _connections = State(initialValue: backend.map { ConnectionsModel(client: start.connections($0)) })
    }

    var body: some View {
        screen
            // Face ID in a window above everything, sheets included.
            .appLock(lock, paired: backend != nil)
            // The one place the member's colours are set; every screen reads them.
            .environment(\.memberLook, start.look)
            .onChange(of: scenePhase) { before, now in
                if now == .active { notifications?.cleared() }
                // Closing the connection tells the backend nobody is watching, so it announces the reply (PUSH-1).
                if now == .background { chat?.wentAway() }
                guard now == .active, before == .background, let chat else { return }
                Task { await chat.reload() }
            }
    }

    @ViewBuilder private var screen: some View {
        if let backend, let chat {
            ChatScreen(model: chat, phone: backend, connections: connections, showsSheet: start.showsSheet,
                       disconnect: forget)
                .task {
                    // Something announced while the app is open (a job's note) shows at once.
                    notifications?.arrived = { Task { await chat.reload() } }
                    if let push = start.push { await notifications?.start(push(backend)) }
                    await chat.reload()
                    guard let first = start.firstMessage, !saidFirst else { return }
                    saidFirst = true
                    chat.draft = first
                    chat.send()
                }
                .onChange(of: chat.signedOut) { _, out in if out { forget() } }
                .onChange(of: connections?.signedOut) { _, out in if out == true { forget() } }
                // The connection screens speak of the assistant by the name the member gave it.
                .onChange(of: chat.assistantName, initial: true) { _, name in connections?.assistantName = name }
        } else {
            WelcomeView(pair: pair)
                .task {
                    guard let link = start.pairingLink else { return }
                    try? await pair(link)
                }
        }
    }

    private func pair(_ text: String) async throws {
        let paired = try await start.pairing.pair(text)
        // No lock straight after signing in.
        lock.signedIn()
        chat = Self.chat(for: paired, start)
        connections = ConnectionsModel(client: start.connections(paired))
        backend = paired
    }

    /// The conversation for a paired phone. It starts with the assistant's name kept with the pairing, so it shows at
    /// once, and keeps the name every load of the conversation brings (ADR-018).
    private static func chat(for backend: PairedBackend, _ start: AppStart) -> ChatModel {
        ChatModel(transport: start.transport(backend), unsent: start.unsent, assistant: backend.assistant,
                  remember: { [pairing = start.pairing] in pairing.remember($0) })
    }

    /// "Disconnect this phone", or the backend no longer knows it: the token, the address and the unsent messages go.
    private func forget() {
        start.pairing.forget()
        start.unsent.save([])
        chat = nil
        connections = nil
        backend = nil
    }
}
