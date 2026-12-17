import PixelKit
import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

/// The colours of the connection screens besides the neutral ones and the member's second colour
/// (experience.md, "Colours").
enum ConnectionColors {
    /// The soft amber box of a warning.
    static func warningBackground(_ scheme: ColorScheme) -> PixelColor {
        scheme == .dark ? PixelColor(0x3F3210) : PixelColor(0xFDF0D5)
    }

    /// Text in the amber box, and the outline of an emptied secret field.
    static func warningText(_ scheme: ColorScheme) -> PixelColor {
        scheme == .dark ? PixelColor(0xF8C55A) : PixelColor(0x7D5200)
    }

    /// The small square before "Needs you".
    static let needsYou = PixelColor(0xF6AA1C)

    /// The surface of cards, fields and the buttons that do not pop.
    static func surface(_ scheme: ColorScheme) -> PixelColor { Neutral.field(scheme) }
}

enum ConnectionMetrics {
    static let inset: CGFloat = 20
    static let corner: CGFloat = 16
    static let field: CGFloat = 52
    static let avatar: CGFloat = 126
}

/// The round back button, top left of every connection screen.
struct BackButton: View {
    var action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: action) {
            Image(systemName: "chevron.left")
                .font(.body.weight(.semibold))
                .foregroundStyle(Neutral.text(scheme).color)
                .frame(width: PixelMetrics.minTapTarget, height: PixelMetrics.minTapTarget)
                .background(ConnectionColors.surface(scheme).color, in: Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Back")
    }
}

/// The back button, the large bold title, and the grey line under it.
struct ScreenHeader: View {
    var title: String
    var subtitle: String?
    var back: (() -> Void)?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let back { BackButton(action: back) }
            VStack(alignment: .leading, spacing: 4) {
                Text(title)
                    .font(.largeTitle.weight(.bold))
                    .foregroundStyle(Neutral.text(scheme).color)
                    .accessibilityAddTraits(.isHeader)
                if let subtitle, !subtitle.isEmpty {
                    Text(subtitle)
                        .font(.subheadline)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                }
            }
            // Large text takes more lines, never an ellipsis.
            .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A group label: small, grey, in the pixel font, in capitals. "Needs you" has a small amber square before it.
struct GroupLabel: View {
    var text: String
    var needsYou = false
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        HStack(spacing: 6) {
            if needsYou {
                Rectangle().fill(ConnectionColors.needsYou.color).frame(width: 8, height: 8)
            }
            PixelText(text, role: .smallLabel)
                .foregroundStyle(Neutral.quiet(scheme).color)
        }
        .padding(.leading, 4)
        .accessibilityAddTraits(.isHeader)
    }
}

/// Rows in one rounded card, with a thin line between rows.
struct RowCard<Item: Identifiable, Row: View>: View {
    var items: [Item]
    @ViewBuilder var row: (Item) -> Row
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(spacing: 0) {
            ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                if index > 0 {
                    Rectangle().fill(Neutral.quiet(scheme).color.opacity(0.25)).frame(height: 1)
                        .padding(.leading, 16)
                }
                row(item)
            }
        }
        .background(ConnectionColors.surface(scheme).color,
                    in: RoundedRectangle(cornerRadius: ConnectionMetrics.corner, style: .continuous))
    }
}

/// A full-width button: the member's second colour with dark text when it is the one that matters, the neutral
/// surface colour with normal text otherwise.
struct WideButton: View {
    var title: String
    var isMain: Bool
    var isEnabled = true
    var isBusy = false
    var action: () -> Void

    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: action) {
            ZStack {
                Text(title).opacity(isBusy ? 0 : 1)
                if isBusy { ProgressView().tint(foreground) }
            }
            .font(.body.weight(isMain ? .bold : .regular))
            .foregroundStyle(foreground)
            .frame(maxWidth: .infinity, minHeight: PixelMetrics.minTapTarget + 8)
            .background((isMain ? look.button : ConnectionColors.surface(scheme)).color, in: Capsule())
            .opacity(isEnabled ? 1 : 0.5)
        }
        .buttonStyle(.plain)
        .disabled(!isEnabled || isBusy)
        .accessibilityLabel(title)
    }

    private var foreground: Color { (isMain ? look.buttonText : Neutral.text(scheme)).color }
}

/// The soft amber box: an optional bold sentence, then the text.
struct WarningBox: View {
    var bold: String?
    var text: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            if let bold { Text(bold).font(.subheadline.weight(.bold)) }
            Text(text).font(.subheadline)
        }
        .foregroundStyle(ConnectionColors.warningText(scheme).color)
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .background(ConnectionColors.warningBackground(scheme).color,
                    in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .accessibilityElement(children: .combine)
    }
}

/// A grey sentence with a small lock before it.
struct LockLine: View {
    var text: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Label {
            Text(text)
        } icon: {
            Image(systemName: "lock.fill").imageScale(.small)
        }
        .font(.footnote)
        .foregroundStyle(Neutral.quiet(scheme).color)
    }
}

/// "What it does": one row per tool, the summary on the left and how it runs on the right. Nothing when empty.
struct WhatItDoes: View {
    var tools: [ConnectionPage.ToolRow]
    @Environment(\.colorScheme) private var scheme

    private struct Item: Identifiable {
        var id: Int
        var tool: ConnectionPage.ToolRow
    }

    var body: some View {
        if !tools.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                GroupLabel(text: "What it does")
                RowCard(items: tools.enumerated().map { Item(id: $0.offset, tool: $0.element) }) { item in
                    HStack(alignment: .firstTextBaseline, spacing: 12) {
                        Text(item.tool.summary)
                            .foregroundStyle(Neutral.text(scheme).color)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        Text(item.tool.how)
                            .font(.subheadline)
                            .foregroundStyle(Neutral.quiet(scheme).color)
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }
}

/// The icon of a connection: the SF Symbol named by the service, or the plain plug sign when there is none or the
/// phone does not have it.
struct ConnectionIcon: View {
    var icon: String?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Image(systemName: ConnectionRow.symbol(for: icon, exists: Self.exists))
            .font(.title3)
            .foregroundStyle(Neutral.text(scheme).color)
            .frame(width: 32)
            .accessibilityHidden(true)
    }

    static func exists(_ name: String) -> Bool {
        #if canImport(UIKit)
        UIImage(systemName: name) != nil
        #else
        true
        #endif
    }
}
