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
        VStack(spacing: 0) {
            HStack(spacing: PixelMetrics.steps(2)) {
                Button(action: back) {
                    // At the left edge of its tap area, as the bin is at the right edge of its own.
                    Image(systemName: "chevron.backward")
                        .font(.title3.weight(.semibold))
                        .frame(minWidth: 44, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Back to side chats")
                Text(chat.title ?? "New side chat")
                    .font(.headline)
                    .lineLimit(1)
                Spacer(minLength: 0)
                // The bin deletes it; "Undo" is offered on the list the sheet goes back to (SIDE-1b).
                Button {
                    Task { await sides.delete(chat) }
                    back()
                } label: {
                    Image(systemName: "trash")
                        .font(.title3)
                        .frame(minWidth: 44, minHeight: 44, alignment: .trailing)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Delete side chat")
            }
            .foregroundStyle(Neutral.text(scheme).color)
            // Inside the sheet's rounded corners, the same at both ends (the owner, question 62).
            .padding(.horizontal, SheetHeader.inset)
            .padding(.top, SheetHeader.top)

            ConversationView(model: model, typing: $typing, attaches: false, answers: SideAnswers(state: { sides.sendState(of: $0, in: chat) }, send: { row in
                Task { await sides.sendAnswer(row, from: chat) }
            }))
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .task { await model.reload() }
    }
}
