import MarcelCore
import PixelKit
import SwiftUI

/// The member's side chats, in a sheet over the conversation (ADR-025): its name and the way back to the conversation,
/// a button to start one, then the list, the one changed last first. Tapping a side chat opens it over the list.
struct SideChatsList: View {
    var sides: SideChatsModel
    var open: (SideChat) -> Void
    /// Back to the conversation.
    var close: () -> Void = {}
    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        // A navigation stack that never pushes, for its bar: the title in the middle and the close button in a circle that
        // follows the sheet's rounded corner, as iOS draws them (design/sheets; the owner, question 66). A side chat is
        // shown instead of the list, not pushed onto it: pushing kept iOS laying it out for ever (SIDE-1b).
        NavigationStack {
            content
                .navigationTitle("Side chats")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .topBarTrailing) { closeButton }
                }
        }
    }

    /// The system's own close button where there is one (iOS 26 on), a cross before it.
    @ViewBuilder private var closeButton: some View {
        if #available(iOS 26.0, *) {
            Button(role: .close, action: close)
                .accessibilityLabel("Back to the conversation")
        } else {
            Button("Back to the conversation", systemImage: "xmark", action: close)
        }
    }

    private var content: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                Task { if let chat = await sides.start() { open(chat) } }
            } label: {
                Label("New side chat", systemImage: "plus")
                    .font(.body.weight(.semibold))
                    .foregroundStyle(look.buttonText.color)
                    .padding(.vertical, PixelMetrics.steps(2))
                    .padding(.horizontal, PixelMetrics.steps(3))
                    .background(look.button.color, in: Capsule())
            }
            .buttonStyle(.plain)
            .accessibilityHint("Starts a new side chat and opens it")
            .padding(.horizontal, PixelMetrics.steps(3))
            .frame(maxWidth: .infinity, alignment: .leading)
            List {
                ForEach(sides.chats) { chat in
                    Button { open(chat) } label: {
                        Text(chat.title ?? "New side chat")
                            .font(.body)
                            .foregroundStyle(Neutral.text(scheme).color)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.vertical, PixelMetrics.steps(2))
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint("Opens the side chat")
                    .listRowBackground(Color.clear)
                    .listRowSeparator(.hidden)
                }

                if let problem = sides.problem {
                    Text(problem)
                        .font(.callout)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .listRowBackground(Color.clear)
                        .listRowSeparator(.hidden)
                } else if sides.chats.isEmpty {
                    Text("No side chats yet. Start one, and it stays here until you delete it.")
                        .font(.callout)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .listRowBackground(Color.clear)
                        .listRowSeparator(.hidden)
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .refreshable { await sides.reload() }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { undoBar }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
    }

    /// "Side chat deleted" and "Undo", while a deletion waits to be sent to the backend (SIDE-1b).
    @ViewBuilder private var undoBar: some View {
        if let gone = sides.pendingDeletion {
            HStack {
                Text("Side chat deleted")
                    .font(.callout)
                    .foregroundStyle(Neutral.text(scheme).color)
                Spacer(minLength: 0)
                Button("Undo") { sides.undoDelete() }
                    .font(.body.weight(.semibold))
                    .foregroundStyle(look.button.color)
                    .frame(minHeight: PixelMetrics.minTapTarget)
                    .accessibilityHint("Brings back \(gone.title ?? "the side chat") as it was")
            }
            .padding(.horizontal, PixelMetrics.steps(3))
            .padding(.vertical, PixelMetrics.steps(2))
            .background(Neutral.background(scheme).color)
        }
    }
}
