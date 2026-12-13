import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI

/// The conversation: Marcel's avatar and name at the top, the messages, and the composer at the bottom.
public struct ChatScreen: View {
    @Bindable var model: ChatModel
    var name: String

    @FocusState private var typing: Bool
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// The bottom of the feed, to scroll to as a reply grows.
    private static let end = "chat.end"

    public init(model: ChatModel, name: String = "Marcel") {
        self.model = model
        self.name = name
    }

    public var body: some View {
        let palette = ChatPalette(scheme)
        VStack(spacing: 0) {
            ChatTopBar(name: name, activity: model.activity)
            feed
            if let problem = model.problem {
                Text(problem)
                    .font(.subheadline)
                    .foregroundStyle(ChatCardKind.failed.label(in: palette).color)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, ChatScreenMetrics.inset)
                    .padding(.vertical, 8)
                    .background(palette.card.color)
            }
            // Never disabled for typing; only the send button waits for the reply to finish.
            ChatComposerField(text: $model.draft, placeholder: "Message \(name)…", fieldLabel: "Message to \(name)",
                              focused: $typing, sendEnabled: model.activity == .idle) { model.send() }
        }
        // The top bar and the composer are on the card colour; it runs on under the status bar and the home bar.
        .background(palette.card.color.ignoresSafeArea())
    }

    private var feed: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: FeedMetrics.spacing) {
                    ForEach(model.messages) { message in
                        FeedRow(message: message).id(message.id)
                    }
                    Color.clear.frame(height: 1).id(Self.end)
                }
                .padding(FeedMetrics.inset)
            }
            .defaultScrollAnchor(.bottom)
            .scrollDismissesKeyboard(.interactively)
            // A new message, or a reply that grew: keep the newest words in view.
            .onChange(of: model.messages.last) {
                withAnimation(reduceMotion ? nil : .default) { proxy.scrollTo(Self.end, anchor: .bottom) }
            }
        }
        .background { BowTiling.chat }
    }
}

enum FeedMetrics {
    static let spacing: CGFloat = PixelMetrics.steps(6)
    static let inset: CGFloat = PixelMetrics.steps(7)
}

/// The strip at the top: Marcel's avatar playing what it is doing, its name, and a few words while it is busy.
struct ChatTopBar: View {
    var name: String
    var activity: ChatModel.Activity

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = ChatPalette(scheme)
        HStack(spacing: 10) {
            AvatarView(state: activity.avatar, size: .medium, name: name)
            VStack(alignment: .leading, spacing: 2) {
                Text(name)
                    .font(.headline.weight(.bold))
                    .foregroundStyle(palette.ink.color)
                if let caption = activity.caption {
                    Text(caption)
                        .font(.footnote)
                        .foregroundStyle(palette.muted.color)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, ChatScreenMetrics.inset)
        .padding(.vertical, 6)
        // Tall enough for the name and the words under it, so the bar does not jump when Marcel starts thinking.
        .frame(maxWidth: .infinity, minHeight: 60, alignment: .leading)
        .background(palette.card.color)
        .overlay(alignment: .bottom) { Rectangle().fill(palette.line.color).frame(height: 1) }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(activity.spoken(name: name))
        .accessibilityAddTraits(.isHeader)
    }
}
