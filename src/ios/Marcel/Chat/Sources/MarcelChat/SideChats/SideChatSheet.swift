import MarcelCore
import PixelKit
import SwiftUI

/// One side chat, in the side chats sheet over the conversation (ADR-025). Its own back button to the list stands at
/// its top, beside the side chat's name; the avatar stays visible above the sheet.
struct SideChatSheet: View {
    var chat: SideChat
    var model: ChatModel
    var sides: SideChatsModel
    var back: () -> Void
    @FocusState private var typing: Bool
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        // A navigation stack that never pushes, for its bar: back and the bin in circles that follow the sheet's rounded
        // corners, the name in the middle (design/sheets; the owner, question 66).
        NavigationStack {
            ConversationView(model: model, typing: $typing, attaches: false, answers: SideAnswers(state: { sides.sendState(of: $0, in: chat) }, send: { row in
                Task { await sides.sendAnswer(row, from: chat) }
            }))
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .navigationTitle(chat.title ?? String(localized: "New side chat", bundle: .module))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button(String(localized: "Back to side chats", bundle: .module), systemImage: "chevron.backward", action: back)
                }
                // The bin deletes it; "Undo" is offered on the list the sheet goes back to (SIDE-1b).
                ToolbarItem(placement: .topBarTrailing) {
                    Button(String(localized: "Delete side chat", bundle: .module), systemImage: "trash") {
                        Task { await sides.delete(chat) }
                        back()
                    }
                }
            }
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .task { await model.reload() }
    }
}
