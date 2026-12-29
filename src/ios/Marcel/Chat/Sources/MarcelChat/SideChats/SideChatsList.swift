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
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("Side chats")
                    .font(.headline)
                    .foregroundStyle(Neutral.text(scheme).color)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 0)
                Button(action: close) {
                    // The cross at the right edge of its tap area, as far in as the title is on the left.
                    Image(systemName: "xmark")
                        .font(.title3.weight(.semibold))
                        .foregroundStyle(Neutral.text(scheme).color)
                        .frame(minWidth: PixelMetrics.minTapTarget, minHeight: PixelMetrics.minTapTarget,
                               alignment: .trailing)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Back to the conversation")
            }
            // Inside the sheet's rounded corners, the same at both ends (the owner, question 62).
            .padding(.horizontal, SheetHeader.inset)
            .padding(.top, SheetHeader.top)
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
