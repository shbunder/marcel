import MarcelCore
import PixelKit
import SwiftUI

/// One message in the feed: yours in a bubble on the right, Marcel's as plain text on the left.
struct FeedRow: View {
    var message: ChatMessage
    var look: MemberLook
    /// The member's reaction on this message of Marcel's, or nil to take it away (MAR-244). Nil: none offered.
    var react: ((String?) -> Void)?

    var body: some View {
        switch message.author {
        case .member: UserBubble(text: message.text, look: look)
        case .marcel:
            MarcelReply(text: message.text, work: message.work, jobLines: message.jobLines,
                        isArriving: message.isArriving, reaction: message.reaction, look: look, react: react)
        }
    }
}

/// Your message: a rounded bubble on the right in the soft tint of your Marcel's colour (ADR-015). A long press on it
/// opens Copy and Share (MAR-140).
struct UserBubble: View {
    var text: String
    var look: MemberLook

    @State private var sharing = false

    var body: some View {
        HStack {
            Spacer(minLength: 64)
            // The menu sits on the bubble, not the whole row, so its preview is the bubble in its own shape.
            ChatBubble(text, look: look)
                .contentShape(.contextMenuPreview, ChatBubbleShape())
                .modifier(MessageMenu(text: text, sharing: $sharing))
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("You said: \(text)")
        .modifier(MessageActions(text: text, share: { sharing = true }))
    }
}

/// Marcel's reply: plain formatted text across the full width, no bubble, drawn by PixelKit's shared Markdown view
/// in its chat style, with the work line at its foot when a tool was used. A long press on it opens Copy and Share,
/// which take the whole answer; no menu while it is still arriving (MAR-140). With `react`, the menu offers reactions
/// too, the member's reaction shows as a badge under it, and VoiceOver has "React" on every part (MAR-244).
struct MarcelReply: View {
    var text: String
    var work: Work?
    /// The jobs this reply added or cancelled, in the backend's words (JOB-3).
    var jobLines: [String]
    /// True while more of the text is on its way.
    var isArriving = false
    /// The member's reaction on it (MAR-244).
    var reaction: String?
    var look: MemberLook = .standIn
    var react: ((String?) -> Void)?

    @Environment(\.openURL) private var openURL
    @State private var sharing = false
    @State private var choosingEmoji = false

    var body: some View {
        let parts = ItemMarkdown.parse(text)
        let copied: String? = isArriving ? nil : MessageCopy.reply(text: text, jobLines: jobLines)
        let reacting = isArriving ? nil : react.map { Reacting(current: reaction, choose: $0) }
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
                            .modifier(ReactAction(offered: reacting != nil, choose: { choosingEmoji = true }))
                    }
                }
            }
            ForEach(Array(jobLines.enumerated()), id: \.offset) { _, line in JobLine(text: line) }
            if let work, !work.steps.isEmpty { WorkLine(work: work) }
            if let reaction, let reacting {
                ReactionBadge(emoji: reaction, look: look) { reacting.choose(nil) }
            } else if let reaction {
                // Still shown while it cannot be changed.
                ReactionBadge(emoji: reaction, look: look) {}.disabled(true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .modifier(MessageMenu(text: copied, sharing: $sharing, reacting: reacting, choosingEmoji: $choosingEmoji))
    }
}

/// "React" as a VoiceOver action of one part of Marcel's message: it opens the full list, the six quick ones first.
struct ReactAction: ViewModifier {
    var offered: Bool
    var choose: () -> Void

    @ViewBuilder func body(content: Content) -> some View {
        if offered { content.accessibilityAction(named: "React", choose) } else { content }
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
            .accessibilityHint(open ? "Hides the steps" : "Lists the steps")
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
            UserBubble(text: message.text, look: look)
            Text(line.sentence)
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
            if let why = line.whatHappened {
                Button { showsWhy.toggle() } label: {
                    Text("What happened")
                        .font(.footnote)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .underline()
                        .frame(minHeight: 28, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityHint(showsWhy ? "Hides the reason" : "Shows the reason")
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
                        Text("Try again")
                            .font(.subheadline.weight(.bold))
                            .foregroundStyle(look.buttonText.color)
                            .padding(.horizontal, 16)
                            .frame(minHeight: PixelMetrics.minTapTarget)
                            .background(look.button.color, in: Capsule())
                    }
                    .disabled(!canRetry)
                    .opacity(canRetry ? 1 : 0.45)
                }
                Button("Dismiss", action: dismiss)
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
            AnyView(view.accessibilityAction(named: "Open \(link.title)") { open(link.url) })
        }
    }
}
