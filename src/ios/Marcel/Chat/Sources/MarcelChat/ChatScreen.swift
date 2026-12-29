import AvatarKit
import MarcelCore
import MarcelWidget
import PixelKit
import SwiftUI
import UIKit

/// The conversation (ADR-015): the avatar centred at the top as the one button, the messages, and the composer.
/// A plain background, no lines, one accent colour (the member's). Older messages run up under the avatar.
///
/// Under the composer, the bar holds the places (ADR-030, ADR-027): the conversation, and the side chats. The animal
/// stands on top in each, and a tap on it opens "Your Marcel". The side chats are a page of their own; the conversation
/// stays as it was behind it, so going back finds it where it was. Pulling up past the end of the messages opens the
/// same page. One side chat comes as a sheet, with the avatar visible above it.
public struct ChatScreen: View {
    @Bindable var model: ChatModel
    /// This phone's pairing, for "This phone" behind the avatar.
    var phone: PairedBackend?
    /// The member's connections, for the "Connections" row of "Your Marcel" and the screens behind it. Nil: no row.
    var connections: ConnectionsModel?
    /// The member's own assistant, for "Your Marcel" behind the avatar.
    var yours: YourMarcelModel
    /// Notifications and Face ID on this phone, for "This phone".
    var settings: PhoneSettings
    /// Where "Ask Marcel" (Siri, Shortcuts, the Action button) leaves what was said, for the message box (MAR-235).
    var inbox: AskInbox
    /// The member's side chats. Nil: no bar, and no side chats (previews).
    var sides: SideChatsModel?
    var disconnect: () -> Void

    /// The full screens over the conversation: "Your Marcel" behind the avatar (PROFILE-1), and the sign-in a
    /// connection card opens (MAR-8).
    private enum Place: Hashable, Identifiable {
        case yourMarcel
        case connect(ConnectionRoute)
        var id: Self { self }
    }

    @State private var place: Place?
    /// How tall the status bar is: the plain ground behind the avatar carries on behind it.
    @State private var statusBar: CGFloat = 0
    /// The place of the bar the member is in.
    @State private var section: ChatSection = .conversation
    /// The side chat open as a sheet, if one is, and the place it was opened from.
    @State private var sideChat: SideChat?
    @State private var sideChatFrom: ChatSection = .sides
    /// Where the avatar ends on the screen, and where the screen ends: a side chat's sheet stands under the avatar.
    @State private var avatarEnd: CGFloat = 0
    @State private var screenHeight: CGFloat = 0
    @FocusState private var typing: Bool
    @Environment(\.memberAvatar) private var avatar
    @Environment(\.colorScheme) private var scheme

    public init(model: ChatModel, phone: PairedBackend? = nil, connections: ConnectionsModel? = nil,
                yours: YourMarcelModel, settings: PhoneSettings = .standIn(), inbox: AskInbox = .shared,
                showsYourMarcel: Bool = false, sides: SideChatsModel? = nil,
                disconnect: @escaping () -> Void = {}) {
        self.model = model
        self.phone = phone
        self.connections = connections
        self.yours = yours
        self.settings = settings
        self.inbox = inbox
        self.sides = sides
        self.disconnect = disconnect
        _place = State(initialValue: showsYourMarcel ? .yourMarcel : nil)
    }

    public var body: some View {
        screen
            .sheet(item: $sideChat, onDismiss: { Task { await sides?.reload() } }) { sideChatSheet($0) }
            .fullScreenCover(item: $place) { open in fullScreen(open) }
            .onOpenURL(perform: openedFromWidget)
            .onChange(of: inbox.arrivals, initial: true) { askedMarcel() }
    }

    /// The place the member is in, with the avatar above it and the bar under it. The conversation is always there,
    /// behind the page Side chats too: so it keeps where the member was in it, and what arrives meanwhile.
    private var screen: some View {
        let pullUp: (() -> Void)? = sides == nil ? nil : { openSides() }
        let note: ((SideChatReference) -> Void)? = sides == nil ? nil : { openNote($0) }
        let onSides = section == .sides && sides != nil
        return ZStack {
            ConversationView(model: model, typing: $typing, connections: connections,
                             connect: { place = .connect($0) }, onPullUp: pullUp, openNote: note)
                .opacity(onSides ? 0 : 1)
                .allowsHitTesting(!onSides)
                .accessibilityHidden(onSides)
            if onSides, let sides {
                SideChatsList(sides: sides) { open($0, from: .sides) }
                    .task { await sides.reload() }
            }
        }
            .safeAreaInset(edge: .top, spacing: 0) {
                ChatAvatarButton(name: model.assistantName, avatar: model.avatar, word: model.statusWord,
                                 needsYou: connections?.needsYou ?? 0) { place = .yourMarcel }
                    // Under the avatar, over the messages: they fade out as they scroll up behind it.
                    .onPlainGround(statusBar: statusBar)
                    .onGeometryChange(for: CGFloat.self, of: { $0.frame(in: .global).maxY }) { avatarEnd = $0 }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                // Gone while the keyboard is up: the keyboard has the room (ADR-025).
                if sides != nil, !typing {
                    SectionBar(section: place(of: section))
                        .transition(.move(edge: .bottom).combined(with: .opacity))
                }
            }
            .animation(.easeOut(duration: 0.2), value: typing)
            // Another place: VoiceOver reads the screen anew, also what came into the conversation while it was behind
            // the page Side chats.
            .onChange(of: section) { UIAccessibility.post(notification: .screenChanged, argument: nil) }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .onGeometryChange(for: CGFloat.self, of: { $0.safeAreaInsets.top }) { statusBar = $0 }
            // Where the screen ends, under the home indicator (and under a keyboard): the sheet stands up from there.
            .onGeometryChange(for: CGFloat.self, of: { $0.frame(in: .global).maxY + $0.safeAreaInsets.bottom }) {
                screenHeight = $0
            }
            // So the avatar's mark turns orange when a connection needs the member, before the menu is opened (MAR-210).
            .task { await connections?.load() }
    }

    @ViewBuilder private func sideChatSheet(_ chat: SideChat) -> some View {
        if let sides {
            SideChatSheet(chat: chat, model: sides.chat(chat), sides: sides, from: sideChatFrom,
                          back: { sideChat = nil }, deleted: {
                              // "Undo" is on the page Side chats.
                              sideChat = nil
                              section = .sides
                          })
                .presentationDetents([.height(sideChatHeight)])
                .presentationDragIndicator(.visible)
                .memberAvatar(avatar)
                .onOpenURL(perform: openedFromWidget)
        }
    }

    private func fullScreen(_ open: Place) -> some View {
        Group {
            switch open {
            case .yourMarcel:
                YourMarcelScreen(model: yours, connections: connections, phone: phone, settings: settings,
                                 disconnect: disconnect) { place = nil }
            case .connect(let route):
                // The same screens as Connections, opened at the offered connection's sign-in.
                if let connections {
                    ConnectionsScreen(model: connections, path: [route]) { place = nil }.memberAvatar(avatar)
                }
            }
        }
        .onOpenURL(perform: openedFromWidget)
    }

    /// The place the bar shows. Choosing the side chats puts the keyboard away first.
    private func place(of shown: ChatSection) -> Binding<ChatSection> {
        Binding(get: { shown }, set: { now in
            if now == .sides { openSides() } else { section = now }
        })
    }

    private var sideChatHeight: CGFloat { SideChatSheet.height(screen: screenHeight, avatarEnd: avatarEnd) }

    private func openSides() {
        typing = false
        section = .sides
    }

    /// Opens one side chat as a sheet over the place it was opened from.
    private func open(_ chat: SideChat, from: ChatSection) {
        typing = false
        sideChatFrom = from
        sideChat = chat
    }

    /// A note from a side chat opens that side chat over the conversation, only while the backend still has it (SIDE-1b).
    private func openNote(_ reference: SideChatReference) {
        Task {
            guard let chat = await sides?.sideChat(withId: reference.id) else { return }
            open(chat, from: .conversation)
        }
    }

    /// "Ask Marcel" opened the app (Siri, or the share sheet): the conversation comes to the front with what was said or
    /// shared in the message box, the keyboard up so it can be changed before it is sent.
    private func askedMarcel() {
        guard inbox.deliver(to: model) else { return }
        (place, sideChat, section) = (nil, nil, .conversation)
        typing = true
    }

    /// The home-screen widget opens the conversation itself, whatever was open on top of it (APP-WIDGET). SwiftUI gives
    /// the link to the screen in front, so the sheets and the full screens listen too.
    private func openedFromWidget(_ url: URL) {
        guard url == AskWidget.url else { return }
        (place, sideChat, section) = (nil, nil, .conversation)
    }
}

/// The avatar, centred, with no backdrop and no line under it, and a small word under it only when Marcel is not simply
/// here. It is the one button: it opens "Your Marcel" (PROFILE-1), and a small mark on it says so (MAR-210). It stands on
/// the screen's plain ground (ADR-025), with no glow and no blur.
struct ChatAvatarButton: View {
    var name: String
    var avatar: AvatarState
    var word: String?
    /// How many connections need the member: the mark is orange when any do.
    var needsYou = 0
    var open: () -> Void
    @Environment(\.memberAvatar) private var look

    var body: some View {
        Button(action: open) {
            VStack(spacing: 0) {
                LivingAvatarView(look: look, state: avatar, box: FeedMetrics.avatar, name: name)
                    .menuMark(needsYou: needsYou > 0)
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
        .accessibilityValue(Self.needsYouSentence(needsYou))
        .accessibilityHint(Self.hint)
        .accessibilityAddTraits(.isHeader)
    }

    /// What VoiceOver says the avatar does.
    static var hint: String {
        String(localized: "Opens Your Marcel: look and name, behaviour, connections and this phone", bundle: .module)
    }

    static func needsYouSentence(_ count: Int) -> String {
        switch count {
        case ...0: ""
        case 1: String(localized: "1 connection needs you", bundle: .module)
        default: String(localized: "\(count) connections need you", bundle: .module)
        }
    }
}

extension View {
    /// The menu mark on the avatar's lower right, close to its feet.
    func menuMark(needsYou: Bool) -> some View {
        overlay(alignment: .bottomTrailing) { AvatarMenuMark(needsYou: needsYou).offset(x: -10, y: -6) }
    }
}

/// The small mark on the avatar that says it opens a menu: three pixel dots on a square plate. Quiet grey, or orange
/// with dark dots when a connection needs the member. Square and wordless, so it is not taken for the orange speech
/// bubble beside the avatar (MAR-165), which has a tail and a word.
struct AvatarMenuMark: View {
    var needsYou: Bool
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        HStack(spacing: 3) {
            ForEach(0..<3, id: \.self) { _ in Rectangle().fill(dots.color).frame(width: 4, height: 4) }
        }
        .padding(.horizontal, 5)
        .padding(.vertical, 5)
        .background(plate.color)
        .overlay(Rectangle().strokeBorder(edge.color, lineWidth: 2))
        .accessibilityHidden(true)
    }

    private var plate: PixelColor { needsYou ? ConnectionColors.needsYou : Neutral.background(scheme) }
    private var dots: PixelColor { needsYou ? Neutral.shadowGrey : Neutral.quiet(scheme) }
    private var edge: PixelColor { needsYou ? Neutral.text(scheme) : Neutral.quiet(scheme) }
}

/// Out of reach, in plain words above the composer (MAR-208): readable text, not a small grey word, so a conversation
/// shown from the phone's copy does not look like lost history.
struct OutOfReachLine: View {
    var text: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Text(text)
            .font(.subheadline)
            .foregroundStyle(Neutral.text(scheme).color)
            .multilineTextAlignment(.center)
            .frame(maxWidth: .infinity)
            .padding(.horizontal, FeedMetrics.inset)
            .padding(.vertical, PixelMetrics.steps(2))
    }
}

/// "answering", "ran into a problem" under the avatar: small, grey, in the pixel font, in capitals.
struct StatusWord: View {
    var text: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        PixelText(text, role: .smallLabel)
            .foregroundStyle(Neutral.quiet(scheme).color)
    }
}
