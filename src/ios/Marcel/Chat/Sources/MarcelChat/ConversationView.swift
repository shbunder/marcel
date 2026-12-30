import MarcelCore
import PixelKit
import SwiftUI

/// The messages of one conversation and its message box. The main conversation (`ChatScreen`) and a side chat
/// (`SideChatSheet`) show it the same way; what is around it differs. Pulling up past the end of the messages calls
/// `onPullUp` (BAR-1).
struct ConversationView: View {
    @Bindable var model: ChatModel
    /// Whether the message box has the keyboard. The screen around it moves it too ("Ask Marcel"), and hides the bar.
    var typing: FocusState<Bool>.Binding
    /// The member's connections, for the cards of connections Marcel offered (MAR-8). Nil: the app has none.
    var connections: ConnectionsModel?
    /// Opens the app's own sign-in for an offered connection.
    var connect: (ConnectionRoute) -> Void = { _ in }
    /// Whether the plus adds a photo or file (MAR-242). Not in a side chat, whose backend takes words only.
    var attaches = true
    /// Pulled up past the end, with nothing still loading or arriving. Nil: a pull does nothing.
    var onPullUp: (() -> Void)?
    /// In a side chat: sending an answer to the conversation (SIDE-1b). Nil in the main conversation.
    var answers: SideAnswers?
    /// In the main conversation: opens the side chat a note came from (SIDE-1b).
    var openNote: ((SideChatReference) -> Void)?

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
    /// How far past the end the member has pulled, as of the last change.
    @State private var pulled: CGFloat = 0
    /// Whether the pull under way began while older messages or a reply were coming in (BAR-1).
    @State private var pullStartedBusy = false
    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    /// The bottom of the feed, to scroll to as a reply grows.
    private static let end = "chat.end"

    var body: some View {
        feed
            .safeAreaInset(edge: .bottom, spacing: 0) {
                VStack(spacing: 0) {
                    // Above the composer, not in the list: a row that comes and goes is not asked of the list (MAR-115).
                    if let line = model.outOfReachLine { OutOfReachLine(text: line) }
                    composer
                }
            }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
    }

    /// Never disabled for typing. While a reply arrives, Stop stands in place of Send (MAR-259). The plus adds a photo or
    /// file, which waits above the field with a cross until it is sent (MAR-242).
    private var composer: some View {
        ChatComposerField(text: $model.draft, placeholder: model.placeholder, fieldLabel: model.fieldLabel,
                          focused: typing, sendEnabled: model.canSend, look: look,
                          stop: model.canStop ? { model.stop() } : nil,
                          plus: attaches ? AnyView(PlusMenu(look: look) { picking = $0 }) : nil,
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
                            FeedRow(message: message, look: look, answers: answers, openNote: openNote,
                                    bytes: { await model.bytes(of: $0) },
                                    assistant: model.assistantName,
                                    answering: model.answeringQuestion, canAnswer: model.canAnswer,
                                    answer: { question, yes in
                                        if model.answer(question, yes: yes) != nil { following.sent() }
                                    }, connections: connections, connect: connect,
                                    fill: { model.fill($0); typing.wrappedValue = true })
                        }
                    }
                    ForEach(model.unsent) { message in
                        UnsentRow(message: message, look: look, canRetry: model.canRetry,
                                  retry: { if model.tryAgain(message.id) != nil { following.sent() } },
                                  dismiss: { model.dismiss(message.id) })
                    }
                }
                // A tap on the plain text of a message, or beside it, puts the keyboard away too (BAR-1). A button or a link
                // takes its own tap first, so it does what it did. On the rows, not the list: the list runs on under the
                // message box, and there it took the tap on Send (SIDE-1b).
                .contentShape(Rectangle())
                .onTapGesture { if typing.wrappedValue { typing.wrappedValue = false } }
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
            // A short conversation cannot scroll, so the keyboard would stay: a downward drag puts it away (BAR-1).
            .simultaneousGesture(DragGesture().onEnded { drag in
                if typing.wrappedValue, KeyboardDrag.closes(drag.translation) { typing.wrappedValue = false }
            })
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
            .onScrollGeometryChange(for: CGFloat.self, of: { PullUp.past($0) }) { _, past in
                pulled = past
            }
            // Where the list stood just before the rows came in: the last place it was seen, before this change.
            .onChange(of: model.earlierArrivals) { _, _ in earlierAnchor = grown }
            .onChange(of: model.earlierFailed) { _, failed in if failed { earlierAnchor = nil } }
            .onScrollPhaseChange { old, phase in
                // The member moves the list: where they are is theirs now.
                if Following.isByTheMember(phase) { earlierAnchor = nil }
                if following.scrolling(Following.isByTheMember(phase)) { goToTheEnd(proxy) }
                // A pull that begins while older messages or a reply come in does not count, even if they are done by
                // the time it is let go (BAR-1).
                if old != .interacting, phase == .interacting { pullStartedBusy = model.isBusy }
                // Let go of the list pulled past its end: the side chats open, unless something is still going on.
                if old == .interacting, phase != .interacting,
                   PullUp.opens(pulled, busy: model.isBusy, startedBusy: pullStartedBusy) {
                    onPullUp?()
                }
            }
            // A new message, or a reply that grew: keep the newest words in view for a member at the bottom. No
            // animation: the words arriving are the motion. A load that brings nothing new moves nothing.
            .onChange(of: Feed.Newest(model.messages)) { showNews(proxy) }
            .onChange(of: model.unsent.count) { showNews(proxy) }
            // "Show in the conversation" on a note (MAR-240): to the reply that wrote it, which stays in view.
            .onChange(of: model.shownRow) { _, row in
                guard let row else { return }
                following.jumped()
                earlierAnchor = nil
                proxy.scrollTo(row, anchor: .top)
                model.shownRow = nil
            }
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

/// Pulling up past the end of the messages opens the side chats (BAR-1, ADR-025).
enum PullUp {
    /// How far past the end the member must pull, in points, before it counts.
    static let distance: CGFloat = 60

    /// How far the list is pulled past its end: negative or zero while it rests within its messages.
    static func past(_ geometry: ScrollGeometry) -> CGFloat {
        past(offset: geometry.contentOffset.y, contentHeight: geometry.contentSize.height,
             containerHeight: geometry.containerSize.height, top: geometry.contentInsets.top,
             bottom: geometry.contentInsets.bottom)
    }

    /// The same, from the numbers of a list. Where a list rests is its end: the bottom of its messages, or, for a short
    /// conversation, the top margin it rests on (`-top`), whichever is further down.
    static func past(offset: CGFloat, contentHeight: CGFloat, containerHeight: CGFloat, top: CGFloat, bottom: CGFloat) -> CGFloat {
        let end = max(-top, contentHeight + bottom - containerHeight)
        return offset - end
    }

    /// Whether a pull that ended at `past` opens the side chats: far enough, and nothing is still arriving or loading,
    /// neither when the pull began (`startedBusy`) nor when it ends.
    static func opens(_ past: CGFloat, busy: Bool, startedBusy: Bool = false) -> Bool {
        past >= distance && !busy && !startedBusy
    }
}

/// A downward drag puts the keyboard away, also where the list cannot scroll (BAR-1).
enum KeyboardDrag {
    /// How far down the drag must go, in points, before it counts.
    static let distance: CGFloat = 30

    /// Whether a drag that ended at `drag` closes the keyboard: down far enough, and more down than sideways.
    static func closes(_ drag: CGSize) -> Bool {
        drag.height >= distance && drag.height > abs(drag.width)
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

