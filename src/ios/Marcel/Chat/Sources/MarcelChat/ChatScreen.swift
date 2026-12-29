import AvatarKit
import MarcelCore
import MarcelWidget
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
    /// The member's own assistant, for Settings behind the avatar.
    var yours: YourMarcelModel
    /// Where "Ask Marcel" (Siri, Shortcuts, the Action button) leaves what was said, for the message box (MAR-235).
    var inbox: AskInbox
    var disconnect: () -> Void

    /// The full screens behind the sheet, and the sign-in a connection card opens (MAR-8).
    private enum Place: Hashable, Identifiable {
        case connections, settings
        case connect(ConnectionRoute)
        var id: Self { self }
    }

    @State private var showsSheet: Bool
    @State private var place: Place?
    /// What was tapped in the sheet: the sheet closes first, then this opens.
    @State private var opens: Place?
    /// How tall the status bar is: the blur band carries on behind it.
    @State private var statusBar: CGFloat = 0
    /// Whether new words are scrolled to: not while the member reads further up.
    @State private var following = Following()
    @State private var hold = FeedHold()
    /// The room above a conversation shorter than the screen.
    @State private var emptySpace: CGFloat = 0
    /// Where the list was before older messages came in above it, so the reader can stay in place (MAR-107).
    @State private var grown: Growth?
    @State private var earlierAnchor: Growth?
    /// The picker the plus asked for (MAR-242).
    @State private var picking: AttachmentSource?
    @FocusState private var typing: Bool
    @Environment(\.memberAvatar) private var avatar
    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    /// The bottom of the feed, to scroll to as a reply grows.
    private static let end = "chat.end"

    public init(model: ChatModel, phone: PairedBackend? = nil, connections: ConnectionsModel? = nil,
                yours: YourMarcelModel, inbox: AskInbox = .shared, showsSheet: Bool = false,
                disconnect: @escaping () -> Void = {}) {
        self.model = model
        self.phone = phone
        self.connections = connections
        self.yours = yours
        self.inbox = inbox
        self.disconnect = disconnect
        _showsSheet = State(initialValue: showsSheet)
    }

    public var body: some View {
        feed
            .safeAreaInset(edge: .top, spacing: 0) {
                ChatAvatarButton(name: model.assistantName, avatar: model.avatar, word: model.statusWord,
                                 needsYou: connections?.needsYou ?? 0) { showsSheet = true }
                    // Under the avatar, over the messages: they blur as they scroll up behind it.
                    .background(alignment: .top) { BlurBand(statusBar: statusBar) }
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                VStack(spacing: 0) {
                    // Above the composer, not in the list: a row that comes and goes is not asked of the list (MAR-115).
                    if let line = model.outOfReachLine { OutOfReachLine(text: line) }
                    composer
                }
            }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .onGeometryChange(for: CGFloat.self, of: { $0.safeAreaInsets.top }) { statusBar = $0 }
            // So the avatar's mark turns orange when a connection needs the member, before the menu is opened (MAR-210).
            .task { await connections?.load() }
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
                .onOpenURL(perform: openedFromWidget)
            }
            .fullScreenCover(item: $place) { open in
                Group {
                    switch open {
                    case .connections:
                        if let connections {
                            ConnectionsScreen(model: connections) { place = nil }.memberAvatar(avatar)
                        }
                    case .settings:
                        SettingsScreen(model: yours) { place = nil }
                    case .connect(let route):
                        // The same screens as Connections, opened at the offered connection's sign-in.
                        if let connections {
                            ConnectionsScreen(model: connections, path: [route]) { place = nil }.memberAvatar(avatar)
                        }
                    }
                }
                .onOpenURL(perform: openedFromWidget)
            }
            .onOpenURL(perform: openedFromWidget)
            .onChange(of: inbox.arrivals, initial: true) { askedMarcel() }
    }

    /// "Ask Marcel" opened the app (Siri, or the share sheet): the conversation comes to the front with what was said or
    /// shared in the message box, the keyboard up so it can be changed before it is sent.
    private func askedMarcel() {
        guard inbox.deliver(to: model) else { return }
        (showsSheet, place, opens) = (false, nil, nil)
        typing = true
    }

    /// The home-screen widget opens the conversation itself, whatever was open on top of it (APP-WIDGET). SwiftUI gives
    /// the link to the screen in front, so the sheet and the full screens listen too.
    private func openedFromWidget(_ url: URL) {
        guard url == AskWidget.url else { return }
        (showsSheet, place, opens) = (false, nil, nil)
    }

    /// Never disabled for typing. While a reply arrives, Stop stands in place of Send (MAR-259). The plus adds a photo or
    /// file, which waits above the field with a cross until it is sent (MAR-242).
    private var composer: some View {
        ChatComposerField(text: $model.draft, placeholder: model.placeholder, fieldLabel: model.fieldLabel,
                          focused: $typing, sendEnabled: model.canSend, look: look,
                          stop: model.canStop ? { model.stop() } : nil,
                          plus: AnyView(PlusMenu(look: look) { picking = $0 }),
                          hasAttachments: !model.attachments.isEmpty) {
            if model.send() != nil { following.sent() }
        } accessory: {
            AttachmentTray(attachments: model.attachments, problem: model.attachmentProblem) { model.remove($0) }
        }
        .modifier(AttachmentPickers(source: $picking, model: model))
    }

    /// A `List`, not a `LazyVStack` in a `ScrollView`: with VoiceOver or another accessibility tool on, SwiftUI never
    /// stopped laying out a `LazyVStack` whose rows differ in height and in number of paragraphs (MAR-115).
    private var feed: some View {
        ScrollViewReader { proxy in
            List {
                Group {
                    // Scrolled to the top, the messages before the newest page are asked for (MAR-107). Always here, so
                    // the list keeps the same rows while they load: a row that comes and goes is not asked of the list.
                    Color.clear.frame(height: 1)
                        .onAppear {
                            guard model.olderCursor != nil else { return }
                            Task { await model.showEarlier() }
                        }
                    ForEach(Feed.items(model.messages)) { item in
                        switch item {
                        case .day(let text, _): DayLineView(text: text)
                        case .message(let message):
                            FeedRow(message: message, look: look, bytes: { await model.bytes(of: $0) },
                                    assistant: model.assistantName,
                                    answering: model.answeringQuestion, canAnswer: model.canAnswer,
                                    answer: { question, yes in
                                        if model.answer(question, yes: yes) != nil { following.sent() }
                                    }, connections: connections, connect: { place = .connect($0) })
                        }
                    }
                    ForEach(model.unsent) { message in
                        UnsentRow(message: message, look: look, canRetry: model.canRetry,
                                  retry: { if model.tryAgain(message.id) != nil { following.sent() } },
                                  dismiss: { model.dismiss(message.id) })
                    }
                }
                .feedRow(EdgeInsets(top: 0, leading: FeedMetrics.inset, bottom: FeedMetrics.spacing,
                                    trailing: FeedMetrics.inset))
                Color.clear.frame(height: 1).id(Self.end).feedRow(EdgeInsets())
            }
            .listStyle(.plain)
            .overlay(alignment: .top) {
                if model.earlierFailed {
                    Button { Task { await model.showEarlier() } } label: { StatusWord(text: String(localized: "Older messages did not load. Try again", bundle: .module)) }
                        .buttonStyle(.plain)
                        .padding(.top, FeedMetrics.avatar)
                }
            }
            .scrollContentBackground(.hidden)
            .environment(\.defaultMinListRowHeight, 0)
            .contentMargins(.bottom, FeedMetrics.inset, for: .scrollContent)
            // A short conversation stands at the bottom, above the composer.
            .contentMargins(.top, FeedMetrics.inset + emptySpace, for: .scrollContent)
            .defaultScrollAnchor(.bottom)
            .background { FeedProbe(hold: hold) }
            .scrollDismissesKeyboard(.interactively)
            .onScrollGeometryChange(for: Following.Place.self, of: { Following.Place($0) }) { old, new in
                // The word under the avatar came or went: iOS moves the conversation with it. Put it back.
                if abs(new.covered - old.covered) >= 1 {
                    // Never past the end: a conversation that became shorter (a dismissed message) keeps its end in view.
                    if !following.isFollowingNow { hold.stay(at: min(old.top, new.top + new.below - FeedMetrics.inset)) }
                } else {
                    following.moved(from: old, to: new)
                }
                // A row turned out taller or shorter than the list thought, or the word came: still at the end. Shorter
                // leaves iOS 27 past the end, with nothing to bring it back (MAR-211).
                if !new.isTheEnd || new.isPastTheEnd, emptySpace == 0, following.isFollowingNow {
                    hold.stay(at: new.top + new.below - FeedMetrics.inset)
                }
            }
            .onScrollGeometryChange(for: Room.self, of: { Room($0) }) { _, room in
                emptySpace = room.emptySpace(now: emptySpace)
            }
            .onScrollGeometryChange(for: Growth.self, of: { Growth($0) }) { _, new in
                // Older messages came in above the reader: where it was, now lower by what they add. The list works out
                // how tall the rows above are in steps, so this follows every step until the member scrolls. Not inside
                // this layout pass: the list is still adding the rows, and moving it there can fail.
                if let anchor = earlierAnchor, new.height > anchor.height {
                    let top = anchor.top + new.height - anchor.height
                    Task { @MainActor in hold.stay(at: top) }
                }
                grown = new
            }
            // Where the list stood just before the rows came in: the last place it was seen, before this change.
            .onChange(of: model.earlierArrivals) { _, _ in earlierAnchor = grown }
            .onChange(of: model.earlierFailed) { _, failed in if failed { earlierAnchor = nil } }
            .onScrollPhaseChange { _, phase in
                // The member moves the list: where they are is theirs now.
                if Following.isByTheMember(phase) { earlierAnchor = nil }
                if following.scrolling(Following.isByTheMember(phase)) { goToTheEnd(proxy) }
            }
            // A new message, or a reply that grew: keep the newest words in view for a member at the bottom. No
            // animation: the words arriving are the motion. A load that brings nothing new moves nothing.
            .onChange(of: Feed.Newest(model.messages)) { showNews(proxy) }
            .onChange(of: model.unsent.count) { showNews(proxy) }
            .onChange(of: emptySpace > 0) { showNews(proxy) }
            // A member at the end stays there as every row takes its new height (MAR-180).
            .onChange(of: textSize) {
                following.textSizeChanged()
                showNews(proxy)
            }
        }
    }

    /// A short conversation is all on screen, and a `List` would push it up past its end.
    private func goToTheEnd(_ proxy: ScrollViewProxy) {
        if emptySpace == 0 { proxy.scrollTo(Self.end, anchor: .bottom) }
    }

    private func showNews(_ proxy: ScrollViewProxy) {
        if following.shouldShowNews() { goToTheEnd(proxy) }
    }
}

/// Where a list is, and how tall its content is (MAR-107).
struct Growth: Equatable {
    var top: CGFloat
    var height: CGFloat

    init(_ geometry: ScrollGeometry) {
        top = geometry.contentOffset.y
        height = geometry.contentSize.height
    }
}

/// How much room there is for the conversation, and how much of it is left.
struct Room: Equatable {
    var shown: CGFloat
    var left: CGFloat

    init(shown: CGFloat, left: CGFloat) {
        self.shown = shown
        self.left = left
    }

    init(_ geometry: ScrollGeometry) {
        // Without what the avatar and the composer cover.
        let shown = geometry.containerSize.height - geometry.contentInsets.top - geometry.contentInsets.bottom
        self.init(shown: shown, left: shown - geometry.contentSize.height)
    }

    /// The empty space that puts a short conversation at the bottom. Each change lays the list out again, which asks this
    /// again, so it has to come to rest:
    /// - what is left counts the empty space of now as conversation, so it is added to;
    /// - less than a point is nothing: rounding alone kept it changing for ever;
    /// - never more than the screen, should an iOS version not count it.
    func emptySpace(now: CGFloat) -> CGFloat {
        abs(left) < 1 ? now : min(max(0, now + left), shown)
    }
}

private extension View {
    /// A row with nothing of the look of a list: no lines, no background, only the room around it.
    func feedRow(_ room: EdgeInsets) -> some View {
        listRowInsets(room).listRowSeparator(.hidden).listRowBackground(Color.clear)
    }
}

enum FeedMetrics {
    static let spacing: CGFloat = PixelMetrics.steps(6)
    static let inset: CGFloat = PixelMetrics.steps(7)
    /// The avatar's box at the top. The 42-pixel avatar zooms by whole numbers, so a 96 pt box draws it 84 pt wide
    /// (ADR-015: about 84 points).
    static let avatar: CGFloat = 96
}

/// The avatar, centred, with no backdrop and no line under it, and a small word under it only when Marcel is not simply
/// here. It is the one button: it opens the menu (the sheet), and a small mark on it says so (MAR-210). The blur band
/// behind it is see-through, not a backdrop.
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
        .accessibilityHint(String(localized: "Opens the menu: your connections, settings and this phone", bundle: .module))
        .accessibilityAddTraits(.isHeader)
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
            // A plate in the screen's own background, so the word reads over a line of text the blur band does not
            // soften at its foot (MAR-108). With nothing behind it the plate cannot be seen.
            .padding(.horizontal, PixelMetrics.steps(1))
            .background(Neutral.background(scheme).color)
    }
}
