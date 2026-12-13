import MarcelCore
import PixelKit
import SwiftUI

/// One message in the feed: yours in a bubble on the right, Marcel's as plain text on the left.
struct FeedRow: View {
    var message: ChatMessage

    var body: some View {
        switch message.author {
        case .member: UserBubble(text: message.text)
        case .marcel: MarcelReply(text: message.text)
        }
    }
}

/// Your message: a rounded bubble on the right in Marcel's rose, with the notch (bottom-right corner squared off).
struct UserBubble: View {
    var text: String

    var body: some View {
        HStack {
            Spacer(minLength: 64)
            ChatBubble(text)
        }
        .frame(maxWidth: .infinity, alignment: .trailing)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("You said: \(text)")
    }
}

/// Marcel's reply: plain formatted text across the full width, no bubble, drawn by PixelKit's shared Markdown view
/// in its chat style. Drawn again with every piece that arrives, so it grows as it is written.
struct MarcelReply: View {
    var text: String

    @Environment(\.openURL) private var openURL

    var body: some View {
        let parts = ItemMarkdown.parse(text)
        // One element for VoiceOver; the reply's web links stay reachable as named actions ("Open the offers").
        MarkdownView(parts: parts, style: .chat)
            .accessibilityElement(children: .combine)
            .modifier(LinkActions(links: parts.flatMap(\.links), open: { openURL($0) }))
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
