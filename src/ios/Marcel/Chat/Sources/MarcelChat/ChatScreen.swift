import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI

/// The conversation (ADR-015): the avatar centred at the top as the one button, the messages, and the composer.
/// A plain background, no lines, one accent colour (the member's). Older messages run up under the avatar.
public struct ChatScreen: View {
    @Bindable var model: ChatModel
    /// This phone's pairing, for the sheet behind the avatar.
    var phone: PairedBackend?
    /// The member's connections, for the "Connections" row of the sheet and the screens behind it. Nil: no row.
    var connections: ConnectionsModel?
    var disconnect: () -> Void

    @State private var showsSheet: Bool
    @State private var showsConnections = false
    /// "Connections" was tapped: the sheet closes first, then Connections opens.
    @State private var opensConnections = false
    /// How tall the status bar is: the blur band carries on behind it.
    @State private var statusBar: CGFloat = 0
    @FocusState private var typing: Bool
    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme

    /// The bottom of the feed, to scroll to as a reply grows.
    private static let end = "chat.end"

    public init(model: ChatModel, phone: PairedBackend? = nil, connections: ConnectionsModel? = nil,
                showsSheet: Bool = false, disconnect: @escaping () -> Void = {}) {
        self.model = model
        self.phone = phone
        self.connections = connections
        self.disconnect = disconnect
        _showsSheet = State(initialValue: showsSheet)
    }

    public var body: some View {
        feed
            .safeAreaInset(edge: .top, spacing: 0) {
                ChatAvatarButton(name: model.assistantName, avatar: model.avatar, word: model.statusWord) { showsSheet = true }
                    // Under the avatar, over the messages: they blur as they scroll up behind it.
                    .background(alignment: .top) { BlurBand(statusBar: statusBar) }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                // Never disabled for typing; only the send button waits for the reply to finish.
                ChatComposerField(text: $model.draft, placeholder: model.placeholder, fieldLabel: model.fieldLabel,
                                  focused: $typing, sendEnabled: model.canSend, look: look) { model.send() }
            }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .onGeometryChange(for: CGFloat.self, of: { $0.safeAreaInsets.top }) { statusBar = $0 }
            .sheet(isPresented: $showsSheet, onDismiss: {
                if opensConnections {
                    opensConnections = false
                    showsConnections = true
                }
            }) {
                PhoneSheet(name: model.assistantName, phone: phone, connections: connections, openConnections: {
                    opensConnections = true
                    showsSheet = false
                }, close: { showsSheet = false }) {
                    showsSheet = false
                    disconnect()
                }
            }
            .fullScreenCover(isPresented: $showsConnections) {
                if let connections {
                    ConnectionsScreen(model: connections) { showsConnections = false }
                        .environment(\.memberLook, look)
                }
            }
    }

    private var feed: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: FeedMetrics.spacing) {
                    ForEach(Feed.items(model.messages)) { item in
                        switch item {
                        case .day(let text, _): DayLineView(text: text)
                        case .message(let message): FeedRow(message: message, look: look).id(message.id)
                        }
                    }
                    ForEach(model.unsent) { message in
                        UnsentRow(message: message, look: look, canRetry: model.canRetry,
                                  retry: { model.tryAgain(message.id) }, dismiss: { model.dismiss(message.id) })
                    }
                    Color.clear.frame(height: 1).id(Self.end)
                }
                .padding(FeedMetrics.inset)
            }
            .defaultScrollAnchor(.bottom)
            .scrollDismissesKeyboard(.interactively)
            // A new message, or a reply that grew: keep the newest words in view. No animation: the words arriving
            // are the motion.
            .onChange(of: model.messages.last) { proxy.scrollTo(Self.end, anchor: .bottom) }
            .onChange(of: model.unsent.count) { proxy.scrollTo(Self.end, anchor: .bottom) }
        }
    }
}

enum FeedMetrics {
    static let spacing: CGFloat = PixelMetrics.steps(6)
    static let inset: CGFloat = PixelMetrics.steps(7)
    /// The avatar's box at the top. The 42-pixel giraffe zooms by whole numbers, so a 96 pt box draws it 84 pt wide
    /// (ADR-015: about 84 points).
    static let avatar: CGFloat = 96
}

/// The avatar, centred, with no backdrop and no line under it, and a small word under it only when Marcel is not simply
/// here. It is the one button: it opens the sheet. The blur band behind it is see-through, not a backdrop.
struct ChatAvatarButton: View {
    var name: String
    var avatar: AvatarState
    var word: String?
    var open: () -> Void

    var body: some View {
        Button(action: open) {
            VStack(spacing: 0) {
                AvatarView(state: avatar, box: FeedMetrics.avatar, name: name)
                if let word { StatusWord(text: word) }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .frame(maxWidth: .infinity)
        .padding(.bottom, 4)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(word.map { "\(name), \($0)" } ?? name)
        .accessibilityHint("Shows your connections and this phone")
        .accessibilityAddTraits([.isButton, .isHeader])
    }
}

/// "answering", "out of reach", "ran into a problem" under the avatar: small, grey, in the pixel font, in capitals.
struct StatusWord: View {
    var text: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        PixelText(text, role: .smallLabel)
            .foregroundStyle(Neutral.quiet(scheme).color)
    }
}
