import MarcelCore
import PixelKit
import SwiftUI

/// One message in the feed: yours in a bubble on the right, Marcel's as plain text on the left.
struct FeedRow: View {
    var message: ChatMessage
    var look: MemberLook

    var body: some View {
        switch message.author {
        case .member: UserBubble(text: message.text, look: look)
        case .marcel: MarcelReply(text: message.text, work: message.work, jobLines: message.jobLines)
        }
    }
}

/// Your message: a rounded bubble on the right in the soft tint of your Marcel's colour (ADR-015).
struct UserBubble: View {
    var text: String
    var look: MemberLook

    var body: some View {
        HStack {
            Spacer(minLength: 64)
            ChatBubble(text, look: look)
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(String(localized: "You said: \(text)", bundle: .module))
    }
}

/// Marcel's reply: plain formatted text across the full width, no bubble, drawn by PixelKit's shared Markdown view
/// in its chat style, with the work line at its foot when a tool was used.
struct MarcelReply: View {
    var text: String
    var work: Work?
    /// The jobs this reply added or cancelled, in the backend's words (JOB-3).
    var jobLines: [String]

    @Environment(\.openURL) private var openURL

    var body: some View {
        let parts = ItemMarkdown.parse(text)
        VStack(alignment: .leading, spacing: 6) {
            if !text.isEmpty {
                // Not combined into one element: each paragraph, heading and table row is read on its own, so a
                // heading is only the heading. Each part's web links are named actions of that part alone, so the
                // "Open" action sits on the sentence that holds the link (MAR-104).
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(Array(parts.enumerated()), id: \.offset) { _, part in
                        MarkdownView(parts: [part], style: .chat)
                            .modifier(LinkActions(links: part.links, open: { openURL($0) }))
                    }
                }
            }
            ForEach(Array(jobLines.enumerated()), id: \.offset) { _, line in JobLine(text: line) }
            if let work, !work.steps.isEmpty { WorkLine(work: work) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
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
            UserBubble(text: message.text, look: look)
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
