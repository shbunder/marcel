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
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                // Never disabled for typing; only the send button waits for the reply to finish.
                ChatComposerField(text: $model.draft, placeholder: model.placeholder, fieldLabel: model.fieldLabel,
                                  focused: $typing, sendEnabled: model.canSend, look: look) { model.send() }
            }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .sheet(isPresented: $showsSheet, onDismiss: {
                if opensConnections {
                    opensConnections = false
                    showsConnections = true
                }
            }) {
                PhoneSheet(phone: phone, connections: connections, openConnections: {
                    opensConnections = true
                    showsSheet = false
                }) {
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

/// The avatar, centred, with nothing behind it and no line under it, and a small word under it only when Marcel is
/// not simply here. It is the one button: it opens the sheet.
struct ChatAvatarButton: View {
    var name: String
    var avatar: AvatarState
    var word: String?
    var open: () -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: open) {
            VStack(spacing: 0) {
                AvatarView(state: avatar, box: FeedMetrics.avatar, name: name)
                if let word {
                    Text(word)
                        .font(.caption)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                }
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

/// Behind the avatar. In version 1 only "This phone" and "Disconnect this phone" (ADR-015).
struct PhoneSheet: View {
    var phone: PairedBackend?
    var connections: ConnectionsModel?
    var openConnections: () -> Void = {}
    var disconnect: () -> Void

    @State private var confirming = false
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            if let connections {
                ConnectionsSheetRow(line: connections.sheetLine, open: openConnections)
                    .task { await connections.load() }
            }
            Text("This phone")
                .font(.headline)
                .foregroundStyle(Neutral.text(scheme).color)
            VStack(alignment: .leading, spacing: 12) {
                if let phone {
                    detail("Connected to", PhoneSheet.address(phone.address))
                    if let since = phone.pairedAt {
                        detail("Since", since.formatted(date: .long, time: .shortened))
                    }
                } else {
                    detail("Connected to", "Not connected")
                }
            }
            // Neutral, not red: the confirmation guards it, and one colour pops per screen.
            Button("Disconnect this phone") { confirming = true }
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .frame(minHeight: PixelMetrics.minTapTarget)
                .confirmationDialog("Disconnect this phone?", isPresented: $confirming, titleVisibility: .visible) {
                    Button("Disconnect", role: .destructive, action: disconnect)
                } message: {
                    Text("To connect it again you need a new link from the person who runs Marcel at home.")
                }
            Spacer(minLength: 0)
        }
        .padding(24)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .presentationDetents([.medium])
    }

    private func detail(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
                .font(.footnote)
                .foregroundStyle(Neutral.quiet(scheme).color)
            Text(value)
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .textSelection(.enabled)
        }
        .accessibilityElement(children: .combine)
    }

    /// The backend's address as a person reads it: no scheme for https, the port when there is one.
    static func address(_ url: URL) -> String {
        guard let host = url.host() else { return url.absoluteString }
        let scheme = url.scheme == "https" ? "" : "\(url.scheme ?? "")://"
        let port = url.port.map { ":\($0)" } ?? ""
        let path = url.path() == "/" ? "" : url.path()
        return scheme + host + port + path
    }
}

/// The sheet's row above "This phone": a link sign, "Connections", and under it in grey "Your sign-ins" or how many
/// need signing in again.
struct ConnectionsSheetRow: View {
    var line: String
    var open: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: open) {
            HStack(spacing: 12) {
                Image(systemName: "link")
                    .font(.title3)
                    .foregroundStyle(Neutral.text(scheme).color)
                    .frame(width: 32)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Connections")
                        .font(.headline)
                        .foregroundStyle(Neutral.text(scheme).color)
                    Text(line)
                        .font(.footnote)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                }
                Spacer()
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Neutral.quiet(scheme).color)
            }
            .frame(minHeight: PixelMetrics.minTapTarget)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}
