import MarcelCore
import PixelKit
import SwiftUI

/// One side chat, as a sheet over the page Side chats or the conversation (ADR-030): the way back on the left, its name
/// in the middle and the bin on the right. The avatar stays visible above the sheet.
struct SideChatSheet: View {
    var chat: SideChat
    var model: ChatModel
    var sides: SideChatsModel
    /// Where the sheet was opened from, which the way back names: the page Side chats, or the conversation (a note).
    var from: ChatSection = .sides
    var back: () -> Void
    /// After the bin: the sheet goes, and "Undo" is offered on the page Side chats.
    var deleted: () -> Void
    @FocusState private var typing: Bool
    @Environment(\.colorScheme) private var scheme

    /// How tall the sheet is: up to just under the avatar, so the avatar stays in view above it (ADR-025). Never less
    /// than half the screen, should the avatar's line grow very tall at the largest text size.
    static func height(screen: CGFloat, avatarEnd: CGFloat) -> CGFloat {
        max(screen - avatarEnd, screen / 2)
    }

    /// The name in the header: the one the list has now, so a new side chat shows the name the backend gave it after the
    /// first message, without being opened again (MAR-346).
    static func title(of chat: SideChat, in sides: SideChatsModel) -> String {
        sides.current(chat).title ?? String(localized: "New side chat", bundle: .module)
    }

    private var backLabel: String {
        from == .sides ? String(localized: "Back to side chats", bundle: .module)
            : String(localized: "Back to the conversation", bundle: .module)
    }

    var body: some View {
        // A navigation stack that never pushes, for its bar: back and the bin in circles that follow the sheet's rounded
        // corners, the name in the middle (design/sheets; the owner, question 66).
        NavigationStack {
            ConversationView(model: model, typing: $typing, attaches: false, answers: SideAnswers(state: { sides.sendState(of: $0, in: chat) }, send: { row in
                Task { await sides.sendAnswer(row, from: chat) }
            }), place: .sheet)
            // The message box measures its room from the sheet's own edge, not from the screen's home indicator, which the
            // sheet does not reach: the same space below as at its sides (the owner, question 82). The keyboard still
            // pushes it up.
            .ignoresSafeArea(.container, edges: .bottom)
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .navigationTitle(Self.title(of: chat, in: sides))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button(backLabel, systemImage: "chevron.backward", action: back)
                }
                // The bin deletes it; "Undo" is offered on the page the sheet goes back to (SIDE-1b).
                ToolbarItem(placement: .topBarTrailing) {
                    Button(String(localized: "Delete side chat", bundle: .module), systemImage: "trash") {
                        Task { await sides.delete(chat) }
                        deleted()
                    }
                }
            }
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .task { await model.reload() }
    }
}
