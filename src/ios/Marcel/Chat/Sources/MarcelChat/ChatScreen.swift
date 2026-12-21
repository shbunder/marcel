import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI

/// The conversation (ADR-015): the avatar centred at the top as the one button, the messages, and the composer.
/// A plain background, no lines, one accent colour (the member's). Older messages run up under the avatar.
///
/// Under the composer, the bar holds the places (ADR-025): the conversation, and the side chats. The side chats list
/// stands where the messages are; a side chat opens as a sheet over this screen, with the avatar still above it.
public struct ChatScreen: View {
    @Bindable var model: ChatModel
    /// This phone's pairing, for the sheet behind the avatar.
    var phone: PairedBackend?
    /// The member's connections, for the "Connections" row of the sheet and the screens behind it. Nil: no row.
    var connections: ConnectionsModel?
    /// The member's own assistant, for Settings behind the avatar.
    var yours: YourMarcelModel
    /// The member's side chats. Nil: no bar, and no side chats (previews).
    var sides: SideChatsModel?
    var disconnect: () -> Void

    /// The full screens behind the sheet.
    private enum Place: String, Identifiable {
        case connections, settings
        var id: Self { self }
    }

    @State private var showsSheet: Bool
    @State private var place: Place?
    /// What was tapped in the sheet: the sheet closes first, then this opens.
    @State private var opens: Place?
    /// How tall the status bar is: the blur band carries on behind it.
    @State private var statusBar: CGFloat = 0
    /// The room the avatar above and the bar below take, for the two pages (see `ChatPages`).
    @State private var pageInsets = EdgeInsets()
    /// Where the avatar's button ends, and the bar starts, on the screen, and how tall the screen is (SIDE-1b).
    @State private var avatarEnd: CGFloat = 0
    @State private var barStart: CGFloat = 0
    @State private var pageHeight: CGFloat = 0
    /// Which place the bar shows: the conversation, or the side chats list.
    @State private var section: ChatSection = .conversation
    /// The side chat open as a sheet over the screen.
    @State private var openSide: SideChat?
    /// The keyboard has the composer: the bar goes away while it does.
    @State private var typing = false
    @Environment(\.memberAvatar) private var avatar
    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme

    public init(model: ChatModel, phone: PairedBackend? = nil, connections: ConnectionsModel? = nil,
                yours: YourMarcelModel, showsSheet: Bool = false, sides: SideChatsModel? = nil,
                disconnect: @escaping () -> Void = {}) {
        self.model = model
        self.phone = phone
        self.connections = connections
        self.yours = yours
        self.sides = sides
        self.disconnect = disconnect
        _showsSheet = State(initialValue: showsSheet)
    }

    public var body: some View {
        // The two places are pages (ChatPages): the conversation is kept as it was left when the member comes back to
        // it, and the page not shown is out of VoiceOver's reach (SIDE-1b).
        ChatPages(section: section, insets: pageInsets,
                  conversation: AnyView(ConversationView(model: model, onPullUp: sides == nil ? nil : { section = .sides },
                                                         composing: section == .conversation, onTyping: { typing = $0 },
                                                         openNote: sides == nil ? nil : { reference in
                                                             // Opens the side chat only while the backend still has it (SIDE-1b).
                                                             Task { if let chat = await sides?.sideChat(withId: reference.id) { openSide = chat } }
                                                         })),
                  sides: AnyView(Group {
                      if let sides {
                          // Between the avatar and the bar, as measured on the screen (SIDE-1b).
                          SideChatsList(sides: sides) { openSide = $0 }
                              .padding(.top, avatarEnd)
                              .padding(.bottom, max(0, pageHeight - barStart))
                      }
                  }))
            // The room the avatar and the bar take, as SwiftUI counts it: the pages are UIKit and cannot see it (SIDE-1b).
            .onGeometryChange(for: EdgeInsets.self, of: { $0.safeAreaInsets }) { pageInsets = $0 }
            .onGeometryChange(for: CGFloat.self, of: { $0.size.height }) { pageHeight = $0 }
            // The pages fill the screen, as the conversation did before: the avatar and the bar lie over their ends.
            .ignoresSafeArea()
        .safeAreaInset(edge: .top, spacing: 0) {
            ChatAvatarButton(name: model.assistantName, avatar: model.avatar, word: model.statusWord) { showsSheet = true }
                // Under the avatar, over the messages: they blur as they scroll up behind it.
                .background(alignment: .top) { BlurBand(statusBar: statusBar) }
                .onGeometryChange(for: CGFloat.self, of: { $0.frame(in: .global).maxY }) { avatarEnd = $0 }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            // Gone while the keyboard is up: the keyboard has the room (ADR-025).
            if let sides, !typing {
                SectionBar(section: $section)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
                    .onGeometryChange(for: CGFloat.self, of: { $0.frame(in: .global).minY }) { barStart = $0 }
            }
        }
        // The list is always up to date when it shows: loaded again each time the member opens it.
        .onChange(of: section) { _, now in
            if now == .sides, let sides { Task { await sides.reload() } }
        }
        .animation(.easeOut(duration: 0.2), value: typing)
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .onGeometryChange(for: CGFloat.self, of: { $0.safeAreaInsets.top }) { statusBar = $0 }
        .sheet(isPresented: $showsSheet, onDismiss: {
            place = opens
            opens = nil
        }) {
            PhoneSheet(name: model.assistantName, phone: phone, connections: connections, openConnections: {
                opens = .connections
                showsSheet = false
            }, openSettings: {
                opens = .settings
                showsSheet = false
            }, close: { showsSheet = false }) {
                showsSheet = false
                disconnect()
            }
            .memberAvatar(avatar)
        }
        .sheet(item: $openSide, onDismiss: {
            // Back on the list: it shows the side chat as it now is (its title may have come).
            if let sides { Task { await sides.reload() } }
        }) { side in
            if let sides {
                SideChatSheet(chat: side, model: sides.chat(side), sides: sides) { openSide = nil }
                    .presentationDetents([.fraction(0.85)])
                    .presentationDragIndicator(.hidden)
                    .memberAvatar(avatar)
            }
        }
        .fullScreenCover(item: $place) { open in
            switch open {
            case .connections:
                if let connections {
                    ConnectionsScreen(model: connections) { place = nil }.memberAvatar(avatar)
                }
            case .settings:
                SettingsScreen(model: yours) { place = nil }
            }
        }
    }
}

/// The avatar, centred, with no backdrop and no line under it, and a small word under it only when Marcel is not simply
/// here. It is the one button: it opens the sheet. The blur band behind it is see-through, not a backdrop.
struct ChatAvatarButton: View {
    var name: String
    var avatar: AvatarState
    var word: String?
    var open: () -> Void
    @Environment(\.memberAvatar) private var look

    var body: some View {
        Button(action: open) {
            VStack(spacing: 0) {
                LivingAvatarView(look: look, state: avatar, box: FeedMetrics.avatar, name: name)
                if let word { StatusWord(text: word) }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .frame(maxWidth: .infinity)
        .padding(.bottom, 4)
        // One button in words for VoiceOver. Without it, VoiceOver tools find the avatar's own "Marcel is free" and the
        // status word inside the button, as buttons of their own.
        .accessibilityRepresentation { Button(word.map { "\(name), \($0)" } ?? name, action: open) }
        .accessibilityHint("Shows your connections, settings and this phone")
        .accessibilityAddTraits(.isHeader)
    }
}

/// "answering", "out of reach", "ran into a problem" under the avatar: small, grey, in the pixel font, in capitals.
struct StatusWord: View {
    var text: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        PixelText(text, role: .smallLabel)
            .foregroundStyle(Neutral.quiet(scheme).color)
            // A plate in the screen's own background, so the word reads over a line of text the blur band does not
            // soften at its foot (MAR-108). With nothing behind it the plate cannot be seen.
            .padding(.horizontal, PixelMetrics.steps(1))
            .background(Neutral.background(scheme).color)
    }
}
