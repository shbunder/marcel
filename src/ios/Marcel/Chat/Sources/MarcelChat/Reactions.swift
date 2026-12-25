import MarcelCore
import PixelKit
import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

/// The member's reaction on one of Marcel's messages (MAR-244, Kairos `design/around-the-avatar`): any emoji. A long
/// press offers six quick ones or the full list; tapping your own takes it away. Marcel reads it at your next message.
struct Reacting {
    /// The six quick ones, in this order, as drawn.
    static let quick = ["❤️", "😂", "👍", "😮", "😢", "🙏"]

    /// The member's reaction now, if any.
    var current: String?
    /// One emoji in place of the one there, or nil to take it away.
    var choose: (String?) -> Void

    /// Choosing the one that is there takes it away.
    func tap(_ emoji: String) { choose(emoji == current ? nil : emoji) }

    /// What VoiceOver says of a quick one.
    func name(of emoji: String) -> String { emoji == current ? "Take away \(emoji)" : "React \(emoji)" }
}

/// The member's reaction as a small round badge under the corner of Marcel's message, in the soft tint of their own
/// bubble: it is theirs. A tap takes it away. VoiceOver reads it after the message: "You reacted 👍".
struct ReactionBadge: View {
    var emoji: String
    var look: MemberLook
    var takeAway: () -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: takeAway) {
            Text(emoji)
                .font(.body)
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
                .background(look.bubble(scheme).color, in: Capsule())
                .frame(minWidth: PixelMetrics.minTapTarget, minHeight: PixelMetrics.minTapTarget, alignment: .leading)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("You reacted \(emoji)")
        .accessibilityHint("Takes your reaction away")
    }
}

/// The full list: the six quick ones, and the phone's own emoji keyboard for any other. Choosing one closes it.
struct EmojiSheet: View {
    var reacting: Reacting

    @Environment(\.dismiss) private var dismiss
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(spacing: 20) {
            Text("React with any emoji")
                .font(.headline)
                .foregroundStyle(Neutral.text(scheme).color)
                .accessibilityAddTraits(.isHeader)
            HStack(spacing: 4) {
                ForEach(Reacting.quick, id: \.self) { emoji in
                    Button { choose(emoji) } label: {
                        Text(emoji)
                            .font(.title2)
                            .frame(minWidth: PixelMetrics.minTapTarget, minHeight: PixelMetrics.minTapTarget)
                            .background(emoji == reacting.current ? Neutral.field(scheme).color : .clear, in: Circle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(reacting.name(of: emoji))
                }
            }
            #if canImport(UIKit)
            EmojiField { choose($0) }
                .frame(height: PixelMetrics.minTapTarget)
                .background(Neutral.field(scheme).color, in: RoundedRectangle(cornerRadius: 12))
                .accessibilityLabel("Any emoji")
            #endif
            Button("Cancel") { dismiss() }
                .foregroundStyle(Neutral.quiet(scheme).color)
                .frame(minHeight: PixelMetrics.minTapTarget)
        }
        .padding(24)
        .presentationDetents([.medium])
    }

    private func choose(_ emoji: String) {
        reacting.tap(emoji)
        dismiss()
    }
}

/// The first emoji typed in a line of text, if it holds one: what the emoji keyboard put there.
enum EmojiTyped {
    static func first(in text: String) -> String? {
        text.first(where: isEmoji).map(String.init)
    }

    /// A picture, not a letter or a digit: shown as an emoji by itself, or made one by what follows it.
    static func isEmoji(_ character: Character) -> Bool {
        guard let first = character.unicodeScalars.first, first.properties.isEmoji else { return false }
        return first.properties.isEmojiPresentation || character.unicodeScalars.count > 1
    }
}

#if canImport(UIKit)
/// A line that opens the phone's emoji keyboard, and gives the first emoji typed in it.
struct EmojiField: UIViewRepresentable {
    var chosen: (String) -> Void

    func makeUIView(context: Context) -> EmojiTextField {
        let field = EmojiTextField()
        field.textAlignment = .center
        field.font = .preferredFont(forTextStyle: .title2)
        field.adjustsFontForContentSizeCategory = true
        field.placeholder = "Type any emoji"
        field.addTarget(context.coordinator, action: #selector(Coordinator.changed(_:)), for: .editingChanged)
        // On the next turn of the run loop: a field not yet in a window cannot take the keyboard.
        DispatchQueue.main.async { field.becomeFirstResponder() }
        return field
    }

    func updateUIView(_ field: EmojiTextField, context: Context) { context.coordinator.chosen = chosen }

    func makeCoordinator() -> Coordinator { Coordinator(chosen: chosen) }

    final class Coordinator: NSObject {
        var chosen: (String) -> Void

        init(chosen: @escaping (String) -> Void) { self.chosen = chosen }

        @objc func changed(_ field: UITextField) {
            guard let emoji = EmojiTyped.first(in: field.text ?? "") else { return }
            field.text = ""
            chosen(emoji)
        }
    }
}

/// A text field whose keyboard is the emoji one, when the phone has it switched on.
final class EmojiTextField: UITextField {
    override var textInputContextIdentifier: String? { "marcel.emoji" }

    override var textInputMode: UITextInputMode? {
        UITextInputMode.activeInputModes.first { $0.primaryLanguage == "emoji" } ?? super.textInputMode
    }
}
#endif
