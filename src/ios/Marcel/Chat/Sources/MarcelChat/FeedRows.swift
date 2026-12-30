import MarcelCore
import PixelKit
import SwiftUI

/// One message in the feed: yours in a bubble on the right, Marcel's as plain text on the left, with a card under it
/// for each thing it asks the member's yes for (MAR-10), for each connection it offered (MAR-8), and for each card it
/// showed (MAR-227).
struct FeedRow: View {
    var message: ChatMessage
    var look: MemberLook
    /// In a side chat: what its answers can do (SIDE-1b). Nil in the main conversation.
    var answers: SideAnswers?
    /// In the main conversation: tapping a note from a side chat opens that side chat.
    var openNote: ((SideChatReference) -> Void)?
    /// Gives the bytes of a photo of the member's message: its own, or fetched from the backend (MAR-242).
    var bytes: (Attachment) async -> Data? = { $0.data }
    var assistant = Assistant.marcel.name
    /// The question whose answer is on its way; nil when none is.
    var answering: String?
    /// Whether a card's buttons work now.
    var canAnswer = true
    var answer: (String, Bool) -> Void = { _, _ in }
    /// The member's connections, for the cards of connections Marcel offered (MAR-8). Nil: the app has none.
    var connections: ConnectionsModel?
    /// Opens the app's own sign-in for an offered connection.
    var connect: (ConnectionRoute) -> Void = { _ in }
    /// Puts the words of a card's button in the message field (MAR-227). Nothing is sent.
    var fill: (String) -> Void = { _ in }

    var body: some View {
        switch message.author {
        case .member: UserBubble(text: message.text, look: look, attachments: message.attachments, bytes: bytes)
        case .marcel:
            if let reference = message.fromSideChat {
                SideNoteRow(text: message.text, reference: reference) { openNote?(reference) }
            } else {
                reply
            }
        }
    }

    private var reply: some View {
        VStack(alignment: .leading, spacing: 12) {
            if !message.text.isEmpty || message.work != nil || !message.jobLines.isEmpty || message.stopped
                || !message.remembered.isEmpty {
                MarcelReply(text: message.text, work: message.work, jobLines: message.jobLines,
                            remembered: message.remembered, stopped: message.stopped, isArriving: message.isArriving)
            }
            ForEach(message.approvals) { approval in
                ApprovalCard(approval: approval, look: look, assistant: assistant,
                             isSending: answering == approval.id || !canAnswer,
                             answer: { yes in answer(approval.id, yes) })
            }
            // By place: one connection offered twice in one reply is two cards, each with an id of its own.
            ForEach(Array(message.offers.enumerated()), id: \.offset) { _, offer in
                let card = OfferCard(offer, connection: connections?.connection(offer.connection),
                                     assistant: assistant)
                ConnectionOfferCard(card: card, look: look,
                                    connect: connections == nil ? nil : card.route.map { route in { connect(route) } })
                    // Whether it is on already, and the sign-in "Connect" opens, come from the member's list.
                    .task { if let connections, connections.phase != .loaded { await connections.load() } }
            }
            ForEach(Array(message.cards.enumerated()), id: \.offset) { _, card in
                ShownCard(card: card, look: look, fill: fill)
            }
            if let answers, !message.isArriving, !message.text.isEmpty {
                SendToConversationLine(state: answers.state(message)) { answers.send(message) }
            }
        }
    }
}

/// What a side chat's answers can do (SIDE-1b): where each one stands in sending it to the conversation, and sending it.
struct SideAnswers {
    var state: (ChatMessage) -> SideChatsModel.NoteSend?
    var send: (ChatMessage) -> Void
}

/// "Send this to the conversation" under an answer of a side chat, and how that goes: being sent, sent, or failed with
/// the reason and "Try again" (SIDE-1b).
struct SendToConversationLine: View {
    var state: SideChatsModel.NoteSend?
    var send: () -> Void

    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        switch state {
        case nil:
            Button(action: send) {
                Text("Send this to the conversation", bundle: .module)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(look.buttonText.color)
                    .padding(.horizontal, 16)
                    .frame(minHeight: PixelMetrics.minTapTarget)
                    .background(look.button.color, in: Capsule())
            }
            .buttonStyle(.plain)
        case .sending?:
            Text("Sending…", bundle: .module)
                .font(.footnote)
                .foregroundStyle(Neutral.quiet(scheme).color)
        case .sent?:
            Text("Sent to the conversation", bundle: .module)
                .font(.footnote)
                .foregroundStyle(Neutral.quiet(scheme).color)
        case .failed(let why)?:
            VStack(alignment: .leading, spacing: 8) {
                Text(why)
                    .font(.footnote)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .fixedSize(horizontal: false, vertical: true)
                Button(action: send) {
                    Text("Try again", bundle: .module)
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(look.buttonText.color)
                        .padding(.horizontal, 16)
                        .frame(minHeight: PixelMetrics.minTapTarget)
                        .background(look.button.color, in: Capsule())
                }
                .buttonStyle(.plain)
            }
        }
    }
}

/// An answer a side chat sent to this conversation: "From your side chat · <title>" over the text, small and grey on top.
/// Tapping it opens the side chat (SIDE-1b).
struct SideNoteRow: View {
    var text: String
    var reference: SideChatReference
    var open: () -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let heading = reference.title.map { String(localized: "From your side chat · \($0)", bundle: .module) }
            ?? String(localized: "From your side chat", bundle: .module)
        VStack(alignment: .leading, spacing: 6) {
            Button(action: open) {
                Text(heading)
                    .font(.footnote)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .frame(minHeight: PixelMetrics.minTapTarget, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint(String(localized: "Opens the side chat", bundle: .module))
            Text(text)
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Your message: a rounded bubble on the right in the soft tint of your Marcel's colour (ADR-015). A long press on it
/// opens Copy and Share (MAR-140).
struct UserBubble: View {
    var text: String
    var look: MemberLook
    /// The photos and files sent with it, above its words (MAR-242).
    var attachments: [Attachment] = []
    var bytes: (Attachment) async -> Data? = { $0.data }

    @State private var sharing = false

    var body: some View {
        HStack {
            Spacer(minLength: 64)
            VStack(alignment: .trailing, spacing: 6) {
                if !attachments.isEmpty { SentAttachments(attachments: attachments, bytes: bytes) }
                // The menu sits on the bubble, not the whole row, so its preview is the bubble in its own shape.
                if !text.isEmpty || attachments.isEmpty {
                    ChatBubble(text, look: look)
                        .contentShape(.contextMenuPreview, ChatBubbleShape())
                        .modifier(MessageMenu(text: text, sharing: $sharing))
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Self.said(text, attachments))
        .modifier(MessageActions(text: text, share: { sharing = true }))
    }

    /// What VoiceOver reads: "You said: What does this say?, with Photo and Scan".
    static func said(_ text: String, _ attachments: [Attachment]) -> String {
        guard !attachments.isEmpty else { return String(localized: "You said: \(text)", bundle: .module) }
        let titles = attachments.map(\.title)
        let with = titles.count == 1
            ? titles[0]
            : String(localized: "\(titles.dropLast().joined(separator: ", ")) and \(titles.last!)", bundle: .module)
        return text.isEmpty
            ? String(localized: "You sent \(with)", bundle: .module)
            : String(localized: "You said: \(text), with \(with)", bundle: .module)
    }
}

/// Marcel's reply: plain formatted text across the full width, no bubble, drawn by PixelKit's shared Markdown view
/// in its chat style, with the work line at its foot when a tool was used. A long press on it opens Copy and Share,
/// which take the whole answer; no menu while it is still arriving (MAR-140).
struct MarcelReply: View {
    var text: String
    var work: Work?
    /// The jobs this reply added or cancelled, in the backend's words (JOB-3).
    var jobLines: [String]
    /// The notes Marcel wrote in this reply, each a "remembered" mark (MAR-240).
    var remembered: [Remembered] = []
    /// The member stopped it while it was written (MAR-259).
    var stopped = false
    /// True while more of the text is on its way.
    var isArriving = false

    @Environment(\.openURL) private var openURL
    @State private var sharing = false

    var body: some View {
        let parts = ItemMarkdown.parse(text)
        let copied: String? = isArriving ? nil : MessageCopy.reply(text: text, jobLines: jobLines)
        VStack(alignment: .leading, spacing: 6) {
            if !text.isEmpty {
                // Not combined into one element: each paragraph, heading and table row is read on its own, so a
                // heading is only the heading. Each part's web links are named actions of that part alone, so the
                // "Open" action sits on the sentence that holds the link (MAR-104). Copy and Share are on every part:
                // each copies the whole answer.
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(Array(parts.enumerated()), id: \.offset) { _, part in
                        MarkdownView(parts: [part], style: .chat)
                            .modifier(LinkActions(links: part.links, open: { openURL($0) }))
                            .modifier(MessageActions(text: copied, share: { sharing = true }))
                    }
                }
            }
            ForEach(Array(jobLines.enumerated()), id: \.offset) { _, line in JobLine(text: line) }
            // By place: one note written twice in one reply is two marks.
            ForEach(Array(remembered.enumerated()), id: \.offset) { _, mark in RememberedMark(mark: mark) }
            if let work, !work.steps.isEmpty { WorkLine(work: work) }
            // The same small grey line as a job's: it is the app's word, not Marcel's.
            if stopped { JobLine(text: ChatMessage.stoppedLine) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .modifier(MessageMenu(text: copied, sharing: $sharing))
    }
}

/// "Job added: every Monday at 08:00. Put the bins out.", small and grey under the reply: what the backend itself
/// says was added or cancelled, so a job Marcel does not mention is still seen (JOB-3).
struct JobLine: View {
    var text: String

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Text(text)
            .font(.caption)
            .foregroundStyle(Neutral.quiet(scheme).color)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// "Remembered", small, under the reply in which Marcel wrote a note (MAR-240). It is the backend's mark, never Marcel's
/// words, so a note Marcel does not mention is still seen. A tap opens the note on the Memory page, where it can be
/// forgotten. VoiceOver reads what was remembered.
struct RememberedMark: View {
    var mark: Remembered

    @Environment(\.openRememberedNote) private var open
    @Environment(\.colorScheme) private var scheme
    @Environment(\.memberLook) private var look

    var body: some View {
        Button { open?(mark) } label: {
            HStack(spacing: 6) {
                Image(systemName: "bookmark.fill")
                    .font(.caption2)
                    .foregroundStyle(look.button.color)
                    .accessibilityHidden(true)
                Text(Self.word)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(Neutral.text(scheme).color)
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .background(ConnectionColors.surface(scheme).color, in: Capsule())
            // The capsule is small; the tap is the size of a finger (44 points).
            .frame(minHeight: PixelMetrics.minTapTarget)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(open == nil)
        // One button in words for VoiceOver, which a double tap presses, as the tone cards do.
        .accessibilityRepresentation {
            if let open {
                Button(Self.spoken(mark)) { open(mark) }
                    .accessibilityHint(String(localized: "Opens the note in your memory", bundle: .module))
            } else {
                Text(Self.spoken(mark))
            }
        }
    }

    static var word: String { String(localized: "Remembered", bundle: .module) }

    /// "Remembered: Ann likes tea."
    static func spoken(_ mark: Remembered) -> String {
        mark.text.isEmpty ? word : String(localized: "Remembered: \(mark.text)", bundle: .module)
    }
}

extension EnvironmentValues {
    /// Opens a note from its "remembered" mark (MAR-240). The conversation sets it; nil: the mark only shows.
    @Entry var openRememberedNote: ((Remembered) -> Void)? = nil
}

/// "Worked 6 s · 2 steps", small and grey, at the foot of a reply; "Working · 5 s · 2 steps" while it lasts, counting
/// the seconds. Tapping it lists the steps.
struct WorkLine: View {
    var work: Work

    @State private var open = false
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Button { open.toggle() } label: {
                // Only a running line ticks; a finished one is drawn once.
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    Text(work.line(now: work.finished == nil ? context.date : .now) ?? "")
                }
                .font(.caption)
                .foregroundStyle(Neutral.quiet(scheme).color)
                .frame(minHeight: 28, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint(open ? String(localized: "Hides the steps", bundle: .module) : String(localized: "Lists the steps", bundle: .module))
            if open {
                ForEach(Array(work.steps.enumerated()), id: \.offset) { _, step in
                    Text(step)
                        .font(.caption)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                }
            }
        }
    }
}

/// "Today", "Yesterday" or the date, small and grey, in the pixel font, in capitals, above the first message of a day.
/// VoiceOver reads the words as written.
struct DayLineView: View {
    var text: String

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        PixelText(text, role: .smallLabel)
            .foregroundStyle(Neutral.quiet(scheme).color)
            .frame(maxWidth: .infinity)
            .accessibilityAddTraits(.isHeader)
    }
}

/// A message Marcel did not answer: your bubble where it was, and under it, on Marcel's side, one plain sentence,
/// "What happened" with the reason behind it, "Try again" in your Marcel's second colour and a quiet "Dismiss".
struct UnsentRow: View {
    var message: UnsentMessage
    var look: MemberLook
    var canRetry: Bool
    var retry: () -> Void
    var dismiss: () -> Void

    @State private var showsWhy = false
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let line = FailureLine(message)
        VStack(alignment: .leading, spacing: 8) {
            UserBubble(text: message.text, look: look, attachments: message.attachments ?? [])
            Text(line.sentence)
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
            if let why = line.whatHappened {
                Button { showsWhy.toggle() } label: {
                    Text("What happened", bundle: .module)
                        .font(.footnote)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .underline()
                        .frame(minHeight: 28, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityHint(showsWhy ? String(localized: "Hides the reason", bundle: .module) : String(localized: "Shows the reason", bundle: .module))
                if showsWhy {
                    Text(why)
                        .font(.footnote)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            HStack(spacing: 8) {
                if line.offersTryAgain {
                    Button(action: retry) {
                        Text("Try again", bundle: .module)
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(look.buttonText.color)
                            .padding(.horizontal, 16)
                            .frame(minHeight: PixelMetrics.minTapTarget)
                            .background(look.button.color, in: Capsule())
                    }
                    .disabled(!canRetry)
                    .opacity(canRetry ? 1 : 0.45)
                }
                Button(String(localized: "Dismiss", bundle: .module), action: dismiss)
                    .font(.subheadline)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .padding(.horizontal, 12)
                    .frame(minHeight: PixelMetrics.minTapTarget)
            }
            .buttonStyle(.plain)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Each web link of a reply as a VoiceOver action ("Open the offers"), opened through `openURL` like a tap.
struct LinkActions: ViewModifier {
    var links: [ItemMarkdown.Link]
    var open: (URL) -> Void

    func body(content: Content) -> some View {
        links.reduce(AnyView(content)) { view, link in
            AnyView(view.accessibilityAction(named: String(localized: "Open \(link.title)", bundle: .module)) { open(link.url) })
        }
    }
}
