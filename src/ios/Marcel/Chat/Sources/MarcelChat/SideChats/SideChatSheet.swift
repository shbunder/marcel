import MarcelCore
import PixelKit
import SwiftUI

/// One side chat, as a sheet over the conversation (ADR-025). Its own back button to the list stands on the sheet,
/// beside the side chat's name; the avatar stays visible above the sheet.
struct SideChatSheet: View {
    var chat: SideChat
    var model: ChatModel
    var back: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: PixelMetrics.steps(2)) {
                Button(action: back) {
                    Image(systemName: "chevron.backward")
                        .font(.title3.weight(.semibold))
                        .frame(minWidth: 44, minHeight: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Back to side chats")
                Text(chat.title ?? "New side chat")
                    .font(.headline)
                    .lineLimit(1)
                Spacer(minLength: 0)
            }
            .foregroundStyle(Neutral.text(scheme).color)
            .padding(.horizontal, PixelMetrics.steps(2))
            .padding(.top, PixelMetrics.steps(2))

            ConversationView(model: model)
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .task { await model.reload() }
    }
}
