import MarcelCore
import PixelKit
import SwiftUI

/// A card Marcel showed under its words, described in A2UI (MAR-227), drawn natively in the look of the connection's
/// card (MAR-8): a quiet edge, never the coloured edge and filled button of a card that asks the member's yes (MAR-10).
///
/// Its buttons are all drawn the same quiet way, whatever A2UI's `primary` says. A tap only puts the button's words in
/// the message field (`fill`), for the member to send or change: a card never sends anything by itself.
struct ShownCard: View {
    var card: A2UICard
    var look: MemberLook
    /// Puts a button's words in the message field.
    var fill: (String) -> Void

    @Environment(\.colorScheme) private var scheme

    /// Every text of the card the member reads or hears, in one place for the Dutch of MAR-250.
    enum Words {
        static var picture: String { String(localized: "Picture", bundle: .module) }
        static var buttonHint: String { String(localized: "Puts these words in your message. Nothing is sent.", bundle: .module) }
    }

    var body: some View {
        Group {
            if let root = card.root {
                CardPart(part: root, look: look, fill: fill)
            } else {
                Text(card.text).font(.body).foregroundStyle(Neutral.text(scheme).color)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Neutral.background(scheme).color, in: RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(Neutral.quiet(scheme).color.opacity(0.4), lineWidth: 1))
        .accessibilityElement(children: .contain)
    }
}

/// One part of a card, with its parts inside.
private struct CardPart: View {
    var part: A2UICard.Part
    var look: MemberLook
    var fill: (String) -> Void

    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var size

    var body: some View {
        switch part {
        case .text(let words, let style):
            Text(words)
                .font(Self.font(style))
                .foregroundStyle(style == .caption ? Neutral.quiet(scheme).color : Neutral.text(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityAddTraits(style == .title || style == .heading ? .isHeader : [])
        case .image(let url):
            AsyncImage(url: url) { image in
                image.resizable().scaledToFit()
            } placeholder: {
                RoundedRectangle(cornerRadius: 10).fill(Neutral.field(scheme).color)
                    .frame(height: 120)
                    .overlay(Image(systemName: "photo").foregroundStyle(Neutral.quiet(scheme).color))
            }
            .frame(maxWidth: .infinity, maxHeight: 240)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(ShownCard.Words.picture)
            .accessibilityAddTraits(.isImage)
        case .row(let children):
            // At the large text sizes a row has no room: its parts go under each other.
            if size.isAccessibilitySize {
                stack(children, vertical: true)
            } else {
                stack(children, vertical: false)
            }
        case .column(let children):
            stack(children, vertical: true)
        case .list(let children, let horizontal):
            if horizontal && !size.isAccessibilitySize {
                ScrollView(.horizontal, showsIndicators: false) { stack(children, vertical: false) }
            } else {
                stack(children, vertical: true)
            }
        case .button(let words, let fills):
            Button { fill(fills) } label: {
                // Its words alone: no icon before them (the owner, SIDE-1b's question).
                Text(words).fixedSize(horizontal: false, vertical: true)
                .font(.body.weight(.semibold))
                .foregroundStyle(Neutral.text(scheme).color)
                .padding(.horizontal, 16)
                .padding(.vertical, 6)
                .frame(minHeight: PixelMetrics.minTapTarget)
                .overlay(RoundedRectangle(cornerRadius: 22).strokeBorder(Neutral.quiet(scheme).color, lineWidth: 1))
                .contentShape(RoundedRectangle(cornerRadius: 22))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(words)
            .accessibilityHint(ShownCard.Words.buttonHint)
        }
    }

    @ViewBuilder
    private func stack(_ parts: [A2UICard.Part], vertical: Bool) -> some View {
        let each = ForEach(Array(parts.enumerated()), id: \.offset) { _, part in
            CardPart(part: part, look: look, fill: fill)
        }
        if vertical {
            VStack(alignment: .leading, spacing: 8) { each }
        } else {
            HStack(alignment: .firstTextBaseline, spacing: 12) { each }
        }
    }

    private static func font(_ style: A2UICard.Part.TextStyle) -> Font {
        switch style {
        case .title: .title2.weight(.bold)
        case .heading: .title3.weight(.semibold)
        case .subheading: .headline
        case .body: .body
        case .caption: .caption
        }
    }
}
