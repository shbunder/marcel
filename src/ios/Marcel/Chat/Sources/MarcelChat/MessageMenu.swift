import MarcelCore
import PixelKit
import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

/// What Copy and Share take from a message (MAR-140): the text as a person would read it.
enum MessageCopy {
    /// A reply: its answer as words (`ItemMarkdown.copyText`), then the job lines the backend wrote under it. Not the
    /// work line ("Worked 6 s · 2 steps"): that says how Marcel worked, not what it said.
    static func reply(text: String, jobLines: [String]) -> String {
        let answer = ItemMarkdown.copyText(ItemMarkdown.parse(text))
        return ([answer] + jobLines).filter { !$0.isEmpty }.joined(separator: "\n\n")
    }

    /// Puts `text` on the pasteboard.
    static func copy(_ text: String) {
        #if canImport(UIKit)
        UIPasteboard.general.string = text
        #endif
    }
}

/// A message's Copy and Share. A long press opens Apple's own menu with those two. `text` nil means no menu: a reply
/// still arriving has none, so Share never sends half an answer; the menu waits until it is complete.
///
/// On Marcel's message the menu starts with the six quick reactions in one row and "More emoji" for the full list
/// (MAR-244). Tapping the one that is there takes it away.
struct MessageMenu: ViewModifier {
    var text: String?
    @Binding var sharing: Bool
    /// Nil: no reactions, as on the member's own message.
    var reacting: Reacting? = nil
    @Binding var choosingEmoji: Bool

    init(text: String?, sharing: Binding<Bool>, reacting: Reacting? = nil,
         choosingEmoji: Binding<Bool> = .constant(false)) {
        self.text = text
        _sharing = sharing
        self.reacting = reacting
        _choosingEmoji = choosingEmoji
    }

    @ViewBuilder func body(content: Content) -> some View {
        if let text, !text.isEmpty {
            content
                .contextMenu {
                    if let reacting {
                        ControlGroup {
                            ForEach(Reacting.quick, id: \.self) { emoji in
                                Button { reacting.tap(emoji) } label: { Text(emoji) }
                                    .accessibilityLabel(reacting.name(of: emoji))
                            }
                        }
                        .controlGroupStyle(.compactMenu)
                        Button("More emoji", systemImage: "face.smiling") { choosingEmoji = true }
                    }
                    Button("Copy") { MessageCopy.copy(text) }
                    Button("Share") { sharing = true }
                }
                .shareSheet(isPresented: $sharing, text: text)
                .sheet(isPresented: $choosingEmoji) {
                    if let reacting { EmojiSheet(reacting: reacting) }
                }
        } else {
            content
        }
    }
}

/// Copy and Share as VoiceOver actions of one element of a message: the rotor and the actions menu list them, and
/// `share` opens the same share sheet as the menu does. Nothing is offered while `text` is nil.
struct MessageActions: ViewModifier {
    var text: String?
    var share: () -> Void

    @ViewBuilder func body(content: Content) -> some View {
        if let text, !text.isEmpty {
            content
                .accessibilityAction(named: "Copy") { MessageCopy.copy(text) }
                .accessibilityAction(named: "Share", share)
        } else {
            content
        }
    }
}

extension View {
    /// Apple's share sheet with `text`, shown while `isPresented`. Nothing leaves the phone before the member chooses
    /// something in it.
    @ViewBuilder func shareSheet(isPresented: Binding<Bool>, text: String) -> some View {
        #if canImport(UIKit)
        sheet(isPresented: isPresented) { ShareSheet(text: text) }
        #else
        self
        #endif
    }
}

#if canImport(UIKit)
/// UIKit's activity view controller, which is Apple's share sheet, with `text` as the one item.
struct ShareSheet: UIViewControllerRepresentable {
    var text: String

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: [text], applicationActivities: nil)
    }

    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}
#endif
