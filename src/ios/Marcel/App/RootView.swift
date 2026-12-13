import MarcelChat
import MarcelCore
import MarcelWelcome
import SwiftUI

/// The welcome screen until the phone is paired, then the conversation. No tab bar. While paired, the Face ID lock
/// covers everything (`AppLock`).
struct RootView: View {
    private let start: AppStart
    @State private var backend: PairedBackend?
    @State private var chat: ChatModel
    @State private var lock: AppLock

    init(start: AppStart) {
        self.start = start
        let lock = AppLock()
        if !start.locks { lock.signedIn() }
        _lock = State(initialValue: lock)
        _backend = State(initialValue: start.pairing.backend)
        _chat = State(initialValue: ChatModel(transport: start.transport))
    }

    var body: some View {
        screen
            // Face ID in a window above everything, sheets included.
            .appLock(lock, paired: backend != nil)
    }

    @ViewBuilder private var screen: some View {
        if backend != nil {
            ChatScreen(model: chat)
                .task {
                    guard let first = start.firstMessage, chat.messages.isEmpty else { return }
                    chat.draft = first
                    chat.send()
                }
        } else {
            WelcomeView { text in
                let paired = try await start.pairing.pair(text)
                // No lock straight after signing in.
                lock.signedIn()
                backend = paired
            }
        }
    }
}
