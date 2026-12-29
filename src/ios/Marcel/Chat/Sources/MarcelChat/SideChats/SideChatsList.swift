import MarcelCore
import PixelKit
import SwiftUI

/// The page Side chats, a place of the bar (ADR-030): under the member's animal its name, one line for each side chat
/// (its name and its day, the one changed last first), and "New side chat" at the bottom. A tap on a line opens that side
/// chat as a sheet over the page.
struct SideChatsList: View {
    var sides: SideChatsModel
    var open: (SideChat) -> Void
    /// What "today" is, for the day on each line.
    var now: () -> Date = Date.init
    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Side chats", bundle: .module)
                .font(.title2.weight(.semibold))
                .foregroundStyle(Neutral.text(scheme).color)
                .accessibilityAddTraits(.isHeader)
                .padding(.horizontal, FeedMetrics.inset)
                .padding(.bottom, PixelMetrics.steps(2))
            list
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            VStack(spacing: 0) {
                undoBar
                newButton
            }
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
    }

    private var list: some View {
        List {
            ForEach(sides.chats) { chat in
                Button { open(chat) } label: { line(chat) }
                    .buttonStyle(.plain)
                    .accessibilityHint(String(localized: "Opens the side chat", bundle: .module))
                    .listRowInsets(EdgeInsets(top: 0, leading: FeedMetrics.inset, bottom: 0, trailing: FeedMetrics.inset))
                    .listRowBackground(Color.clear)
                    .listRowSeparator(.hidden)
            }

            if let problem = sides.problem {
                quiet(problem)
            } else if sides.chats.isEmpty {
                quiet(String(localized: "No side chats yet. Start one, and it stays here until you delete it.", bundle: .module))
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .refreshable { await sides.reload() }
    }

    /// One line: the side chat's name, and its day on the right. At the largest text sizes the day goes under the name.
    private func line(_ chat: SideChat) -> some View {
        let layout = textSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: PixelMetrics.steps(1)))
            : AnyLayout(HStackLayout(alignment: .firstTextBaseline, spacing: PixelMetrics.steps(2)))
        return layout {
            Text(chat.title ?? String(localized: "New side chat", bundle: .module))
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .lineLimit(textSize.isAccessibilitySize ? 3 : 1)
                .frame(maxWidth: .infinity, alignment: .leading)
            if let updated = chat.updated {
                Text(DayLine.short(for: updated, now: now(), calendar: .current))
                    .font(.subheadline)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .fixedSize()
            }
        }
        .frame(minHeight: PixelMetrics.minTapTarget)
        .padding(.vertical, PixelMetrics.steps(1))
        .contentShape(Rectangle())
    }

    private func quiet(_ text: String) -> some View {
        Text(text)
            .font(.callout)
            .foregroundStyle(Neutral.quiet(scheme).color)
            .listRowInsets(EdgeInsets(top: PixelMetrics.steps(2), leading: FeedMetrics.inset, bottom: 0,
                                      trailing: FeedMetrics.inset))
            .listRowBackground(Color.clear)
            .listRowSeparator(.hidden)
    }

    /// The one coloured button of the page, at the bottom (ADR-030).
    private var newButton: some View {
        Button {
            Task { if let chat = await sides.start() { open(chat) } }
        } label: {
            Label(String(localized: "New side chat", bundle: .module), systemImage: "plus")
                .font(.body.weight(.semibold))
                .foregroundStyle(look.buttonText.color)
                .frame(maxWidth: .infinity, minHeight: PixelMetrics.minTapTarget)
                .padding(.vertical, PixelMetrics.steps(1))
                .background(look.button.color, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityHint(String(localized: "Starts a new side chat and opens it", bundle: .module))
        .padding(.horizontal, FeedMetrics.inset)
        .padding(.vertical, PixelMetrics.steps(2))
        .background(Neutral.background(scheme).color)
    }

    /// "Side chat deleted" and "Undo", while a deletion waits to be sent to the backend (SIDE-1b).
    @ViewBuilder private var undoBar: some View {
        if let gone = sides.pendingDeletion {
            HStack {
                Text("Side chat deleted", bundle: .module)
                    .font(.callout)
                    .foregroundStyle(Neutral.text(scheme).color)
                Spacer(minLength: 0)
                Button(String(localized: "Undo", bundle: .module)) { sides.undoDelete() }
                    .font(.body.weight(.semibold))
                    .foregroundStyle(look.button.color)
                    .frame(minHeight: PixelMetrics.minTapTarget)
                    .accessibilityHint(gone.title.map { String(localized: "Brings back \($0) as it was", bundle: .module) }
                                        ?? String(localized: "Brings back the side chat as it was", bundle: .module))
            }
            .padding(.horizontal, FeedMetrics.inset)
            .padding(.vertical, PixelMetrics.steps(1))
            .background(Neutral.background(scheme).color)
        }
    }
}
