import SwiftUI

// The screens beyond the chat in the chat's language (ADR-007, wireframe Q2 v10, S-18.6): a white header with a thin line
// under it, white rounded cards with a thin edge on the soft ground, state as a coloured frame, small pixel labels only
// for group titles and badges, and a rounded composer. Body text is the system font (Dynamic Type).

/// A screen's top strip: an optional "‹" back button, the title in bold body text with an optional line under it, and
/// whatever goes on the right ("+ New", "Notes").
public struct ChatHeader<Trailing: View>: View {
    public var title: String
    public var subtitle: String?
    /// What VoiceOver reads for the title; the title and subtitle when nil.
    public var spoken: String?
    /// When set, VoiceOver reads the title (a heading) and the subtitle as two items, the subtitle with these words.
    public var subtitleSpoken: String?
    public var back: (() -> Void)?
    public var backLabel: String
    public var trailing: Trailing

    @Environment(\.colorScheme) private var scheme

    public init(_ title: String, subtitle: String? = nil, spoken: String? = nil, subtitleSpoken: String? = nil,
                back: (() -> Void)? = nil, backLabel: String? = nil, @ViewBuilder trailing: () -> Trailing) {
        self.title = title
        self.subtitle = subtitle
        self.spoken = spoken
        self.subtitleSpoken = subtitleSpoken
        self.back = back
        self.backLabel = backLabel ?? String(localized: "Back", bundle: .module)
        self.trailing = trailing()
    }

    public var body: some View {
        let palette = ChatPalette(scheme)
        HStack(alignment: .center, spacing: 6) {
            if let back {
                Button(action: back) {
                    Text(verbatim: "‹")
                        .font(.title.weight(.semibold))
                        .foregroundStyle(palette.ink.color)
                        .frame(width: PixelMetrics.minTapTarget, height: PixelMetrics.minTapTarget)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(backLabel)
            }
            if let subtitleSpoken {
                titles(palette, subtitleSpoken: subtitleSpoken)
            } else {
                titles(palette, subtitleSpoken: nil)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(spoken ?? [title, subtitle].compactMap { $0 }.joined(separator: ". "))
                    .accessibilityAddTraits(.isHeader)
            }
            Spacer(minLength: 8)
            trailing
        }
        .padding(.leading, back == nil ? ChatScreenMetrics.inset : 4)
        .padding(.trailing, ChatScreenMetrics.inset)
        .padding(.vertical, back == nil ? 12 : 4)
        .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
        .background(palette.card.color)
        .overlay(alignment: .bottom) { Rectangle().fill(palette.line.color).frame(height: 1) }
    }

    private func titles(_ palette: ChatPalette, subtitleSpoken: String?) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title)
                .font(.headline.weight(.bold))
                .foregroundStyle(palette.ink.color)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            if let subtitle {
                Text(subtitle)
                    .font(.footnote)
                    .foregroundStyle(palette.muted.color)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityLabel(subtitleSpoken ?? subtitle)
            }
        }
    }
}

extension ChatHeader where Trailing == EmptyView {
    public init(_ title: String, subtitle: String? = nil, spoken: String? = nil, subtitleSpoken: String? = nil,
                back: (() -> Void)? = nil, backLabel: String? = nil) {
        self.init(title, subtitle: subtitle, spoken: spoken, subtitleSpoken: subtitleSpoken, back: back,
                  backLabel: backLabel) { EmptyView() }
    }
}

/// How a card on the soft ground is drawn: white with a thin grey edge, or framed in a state's colour (2 pt); only a
/// "needs you" card is tinted.
public enum ChatSurfaceStyle: Equatable, Sendable {
    /// White, thin grey edge.
    case plain
    /// White (or the needs-you tint), framed in that kind's colour.
    case framed(ChatCardKind)
    /// The well colour with a thin edge: code, a note, a problem line.
    case well
    /// No fill, a dashed edge: "+ New".
    case dashed
}

extension View {
    /// A white rounded card on the soft ground (12 pt corners), or framed in a state's colour.
    public func chatSurface(_ style: ChatSurfaceStyle = .plain, radius: CGFloat = ChatScreenMetrics.radius)
        -> some View {
        modifier(ChatSurface(style: style, radius: radius))
    }
}

struct ChatSurface: ViewModifier {
    var style: ChatSurfaceStyle
    var radius: CGFloat

    @Environment(\.colorScheme) private var scheme

    func body(content: Content) -> some View {
        let palette = ChatPalette(scheme)
        let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
        switch style {
        case .plain:
            content
                .background(palette.card.color, in: shape)
                .overlay(shape.strokeBorder(palette.line.color, lineWidth: 1))
        case .framed(let kind):
            content
                .background(kind.ground(in: palette).color, in: shape)
                .overlay(shape.strokeBorder(kind.frame(in: palette).color, lineWidth: ChatCard<EmptyView>.frameWidth))
        case .well:
            content
                .background(palette.well.color, in: shape)
                .overlay(shape.strokeBorder(palette.line.color, lineWidth: 1))
        case .dashed:
            content
                .overlay(shape.strokeBorder(palette.muted.color, style: StrokeStyle(lineWidth: 1.5, dash: [5, 4])))
        }
    }
}

/// A group title on the soft ground ("TODAY", "MEMORY"): small pixel capitals in the muted colour.
public struct ChatSectionTitle: View {
    public var title: String
    public var spoken: String?

    @Environment(\.colorScheme) private var scheme

    public init(_ title: String, spoken: String? = nil) {
        self.title = title
        self.spoken = spoken
    }

    public var body: some View {
        PixelText(title, role: .smallLabel)
            .foregroundStyle(ChatPalette(scheme).muted.color)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 6)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(spoken ?? title)
            .accessibilityAddTraits(.isHeader)
    }
}

/// A small filled badge in a state's colour ("1 NEEDS YOU", "UPDATED"): white (dark mode: card) text on the label
/// colour, rounded.
public struct ChatBadge: View {
    public var text: String
    public var kind: ChatCardKind

    @Environment(\.colorScheme) private var scheme

    public init(_ text: String, kind: ChatCardKind = .needsYou) {
        self.text = text
        self.kind = kind
    }

    public var body: some View {
        let palette = ChatPalette(scheme)
        PixelText(text, role: .smallLabel)
            .foregroundStyle(Self.text(kind, in: palette).color)
            .lineLimit(1)
            .fixedSize()
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .background(Self.fill(kind, in: palette).color, in: Capsule())
    }

    /// "Needs you" is the wireframe's bright gold with dark letters; the others are their label colour with light ones.
    public nonisolated static func fill(_ kind: ChatCardKind, in palette: ChatPalette) -> PixelColor {
        kind == .needsYou ? kind.frame(in: palette) : kind.label(in: palette)
    }

    public nonisolated static func text(_ kind: ChatCardKind, in palette: ChatPalette) -> PixelColor {
        kind == .needsYou ? palette.youInk : kind.buttonText(in: palette)
    }
}

/// An outlined rounded button on the soft ground ("Ask about this", "Open in GitHub", "Open tracker"), in a state's
/// colour, at least 44 pt tall.
public struct ChatPillButton: View {
    public var title: String
    public var kind: ChatCardKind
    public var filled: Bool
    public var action: () -> Void

    @Environment(\.colorScheme) private var scheme

    public init(_ title: String, kind: ChatCardKind = .done, filled: Bool = false, action: @escaping () -> Void) {
        self.title = title
        self.kind = kind
        self.filled = filled
        self.action = action
    }

    public var body: some View {
        let palette = ChatPalette(scheme)
        let ink = kind.label(in: palette)
        Button(action: action) {
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle((filled ? kind.buttonText(in: palette) : ink).color)
                .lineLimit(1)
                .padding(.horizontal, 14)
                .frame(minHeight: PixelMetrics.minTapTarget)
                .background(filled ? ink.color : palette.card.color, in: Capsule())
                .overlay(Capsule().strokeBorder(ink.color, lineWidth: 1.5))
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .fixedSize()
        .accessibilityLabel(title)
    }
}

/// "Open tracker" (B-46): a coding project's tracker page, shown only when the project has one.
public struct TrackerButton: View {
    public var url: URL

    @Environment(\.openURL) private var openURL

    public init(url: URL) {
        self.url = url
    }

    public var body: some View {
        ChatPillButton(String(localized: "Open tracker", bundle: .module), kind: .started) { openURL(url) }
            .accessibilityHint(String(localized: "Opens the project's tracker", bundle: .module))
    }

    /// The tracker's address when it is one the app may open (http or https with a host), else nil: nothing shows.
    public static func url(_ text: String?) -> URL? {
        guard let text, let url = URL(string: text), let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http", url.host != nil else { return nil }
        return url
    }
}

/// Where a message box stands: at the foot of the screen, or at the foot of a sheet with rounded bottom corners.
public enum ComposerPlace: Sendable {
    case screen, sheet
}

/// A rounded composer: the text field (or, for snapshots, its words) on the well colour with a thin edge, and a round
/// send button in Marcel's rose, on a white strip with a thin line above it. What goes with the next message (mention
/// chips, an attachment) sits above the field on the same strip, at the same inset.
public struct ChatComposerField<Accessory: View>: View {
    @Binding public var text: String
    public var placeholder: String
    public var fieldLabel: String
    /// Snapshots: `ImageRenderer` draws a text field as a yellow box, so draw its words instead.
    public var still: Bool
    public var focused: FocusState<Bool>.Binding?
    public var send: () -> Void
    /// What VoiceOver calls the send button ("Send").
    public var sendLabel: String
    /// False while nothing may be sent (a reply is still arriving); typing stays possible.
    public var sendEnabled: Bool
    /// While set, a Stop button stands in place of Send, and does this: a reply is arriving that can be stopped.
    public var stop: (() -> Void)?
    /// Above the field, on the strip: what goes with the next message.
    public var accessory: Accessory
    /// Left of the field: the plus that adds a photo or a file (MAR-242). Nil: nothing there.
    public var plus: AnyView?
    /// Something goes with the next message (a photo, a file), so it can be sent without words.
    public var hasAttachments: Bool
    /// The member's own colours. When set, the composer is quiet (ADR-015): the plain background, no lines, the
    /// field a shade of the background, and the send button in the member's button colour with dark text.
    public var look: MemberLook?
    /// At the foot of the screen, or of a sheet: in a sheet it keeps the same space left, right and below, and its round
    /// ends follow the sheet's corners (MAR-346; the owner, questions 62 and 82).
    public var place: ComposerPlace

    @Environment(\.colorScheme) private var scheme

    public init(text: Binding<String>, placeholder: String, fieldLabel: String, still: Bool = false,
                focused: FocusState<Bool>.Binding? = nil, sendLabel: String? = nil, sendEnabled: Bool = true,
                look: MemberLook? = nil, stop: (() -> Void)? = nil, plus: AnyView? = nil, hasAttachments: Bool = false,
                place: ComposerPlace = .screen,
                send: @escaping () -> Void, @ViewBuilder accessory: () -> Accessory) {
        self.look = look
        self.place = place
        self.plus = plus
        self.hasAttachments = hasAttachments
        self.stop = stop
        self.sendLabel = sendLabel ?? String(localized: "Send", bundle: .module)
        self.sendEnabled = sendEnabled
        _text = text
        self.placeholder = placeholder
        self.fieldLabel = fieldLabel
        self.still = still
        self.focused = focused
        self.send = send
        self.accessory = accessory()
    }

    var canSend: Bool { sendEnabled && hasSomething }

    /// Words or an attachment to send.
    private var hasSomething: Bool { hasAttachments || !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    /// One button on the right, or none (ADR-030, MAR-346): Stop while a reply arrives, Send when there is something to
    /// send, and nothing while the box is empty. The microphone takes that place once talking to Marcel is built.
    var showsButton: Bool { stop != nil || hasSomething }

    /// How round the field and the round button are: half their height, 44 points.
    public static var fieldRadius: CGFloat { PixelMetrics.minTapTarget / 2 }

    /// The round button's width and height: as large as the buttons iOS puts in a sheet's bar.
    public static var buttonSize: CGFloat { PixelMetrics.minTapTarget }

    /// In a sheet the round button follows the rules of the sheet's own buttons, the way back and the bin (MAR-346, the
    /// owner on question 84): iOS's glass, tinted in the member's colour as iOS tints a bar's main action, and concentric
    /// with the sheet's corner. iOS before 26 has no glass and keeps the plain circle.
    var wearsSystemGlass: Bool { place == .sheet }

    /// The room around the box. In a sheet: the same left, right and below, the sheet's corner radius less the box's,
    /// so that the box's round ends are concentric with the sheet's corners.
    public static func padding(in place: ComposerPlace) -> EdgeInsets {
        switch place {
        case .screen:
            return EdgeInsets(top: 8, leading: ChatScreenMetrics.inset, bottom: 8, trailing: ChatScreenMetrics.inset)
        case .sheet:
            let room = ChatScreenMetrics.sheetCorner - fieldRadius
            return EdgeInsets(top: 8, leading: room, bottom: room, trailing: room)
        }
    }

    public var body: some View {
        let palette = ChatPalette(scheme)
        VStack(alignment: .leading, spacing: 8) {
            accessory
            bar(palette)
        }
        .padding(Self.padding(in: place))
        .background((look == nil ? palette.card : Neutral.background(scheme)).color)
        .overlay(alignment: .top) {
            if look == nil { Rectangle().fill(palette.line.color).frame(height: 1) }
        }
    }

    private var fieldFill: PixelColor { look == nil ? ChatPalette(scheme).well : Neutral.field(scheme) }
    private var fieldBorder: Color { look == nil ? ChatPalette(scheme).line.color : .clear }

    /// Whether the round button can be tapped: to send, or to stop.
    private var lit: Bool { canSend || stop != nil }

    private func sendFill(_ palette: ChatPalette) -> PixelColor {
        guard lit else { return look == nil ? palette.well : Neutral.field(scheme) }
        return look?.button ?? ChatCardKind.done.label(in: palette)
    }

    private func sendInk(_ palette: ChatPalette) -> PixelColor {
        guard lit else { return look == nil ? palette.muted : Neutral.quiet(scheme) }
        return look?.buttonText ?? ChatCardKind.done.buttonText(in: palette)
    }

    private func bar(_ palette: ChatPalette) -> some View {
        HStack(alignment: .bottom, spacing: 8) {
            if let plus { plus }
            field(palette)
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: PixelMetrics.minTapTarget, alignment: .leading)
                .background(fieldFill.color, in: RoundedRectangle(cornerRadius: Self.fieldRadius, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: Self.fieldRadius, style: .continuous)
                    .strokeBorder(fieldBorder, lineWidth: 1))
            if showsButton { roundButton(palette) }
        }
    }

    @ViewBuilder private func roundButton(_ palette: ChatPalette) -> some View {
        if wearsSystemGlass, #available(iOS 26, *) {
            Button(action: stop ?? send) {
                roundButtonSign(palette)
            }
            .buttonStyle(.plain)
            .glassEffect(lit ? .regular.tint(sendFill(palette).color).interactive() : .regular, in: Circle())
            .disabled(!lit)
            .accessibilityLabel(roundButtonLabel)
        } else {
            Button(action: stop ?? send) {
                roundButtonSign(palette)
                    .background(sendFill(palette).color, in: Circle())
                    .overlay(Circle().strokeBorder(lit ? Color.clear : fieldBorder, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .disabled(!lit)
            .accessibilityLabel(roundButtonLabel)
        }
    }

    private var roundButtonLabel: String { stop == nil ? sendLabel : String(localized: "Stop", bundle: .module) }

    private func roundButtonSign(_ palette: ChatPalette) -> some View {
        Image(systemName: stop == nil ? "arrow.up" : "stop.fill")
            .font(.body.weight(.bold))
            // It grows with the text until the circle is full.
            .dynamicTypeSize(...DynamicTypeSize.accessibility1)
            .foregroundStyle(sendInk(palette).color)
            .frame(width: Self.buttonSize, height: Self.buttonSize)
            .contentShape(Circle())
    }

    @ViewBuilder private func field(_ palette: ChatPalette) -> some View {
        if still {
            Text(text.isEmpty ? placeholder : text)
                .font(.body)
                .foregroundStyle((text.isEmpty ? palette.muted : palette.ink).color)
                .fixedSize(horizontal: false, vertical: true)
        } else if let focused {
            editable(palette).focused(focused)
        } else {
            editable(palette)
        }
    }

    private func editable(_ palette: ChatPalette) -> some View {
        TextField(text: $text, axis: .vertical) {
            Text(placeholder).foregroundStyle((look == nil ? palette.muted : Neutral.quiet(scheme)).color)
        }
        .lineLimit(1...5)
        .font(.body)
        .foregroundStyle((look == nil ? palette.ink : Neutral.text(scheme)).color)
        .tint((look?.sign ?? ChatCardKind.done.label(in: palette)).color)
        .accessibilityLabel(fieldLabel)
    }
}

/// Spacing shared by the chat-look screens.
public enum ChatScreenMetrics {
    /// Side inset of a screen's content.
    public static let inset: CGFloat = 14
    /// Corner radius of a card or tile.
    public static let radius: CGFloat = 12
    /// The corner radius of a sheet that does not fill the screen, as iOS 26 and 27 draw it on an iPhone 17: measured in
    /// the simulator (MAR-346). What stands in a sheet's lower corners keeps this less its own radius from the edges.
    public static let sheetCorner: CGFloat = 52
    /// Space between cards.
    public static let gap: CGFloat = 10
    /// Inside a card.
    public static let padding = EdgeInsets(top: 10, leading: 12, bottom: 10, trailing: 12)
    /// A screen's content under its header.
    public static let content = EdgeInsets(top: 12, leading: inset, bottom: 16, trailing: inset)
}

extension ChatPalette {
    /// The text pairs the chat-look screens add (S-18.6), held to 4.5:1 by PixelKit's `ChatScreensTests`.
    public var screenTextPairs: [(name: String, text: PixelColor, on: PixelColor)] {
        var pairs: [(String, PixelColor, PixelColor)] = [
            ("ink on ground", ink, well), ("muted on ground", muted, well), ("ink on header", ink, card),  // not shown: a name in the contrast tests
            ("muted on header", muted, card),  // not shown: a name in the contrast tests
        ]
        for kind in ChatCardKind.allCases {
            pairs.append(("\(kind) badge text", ChatBadge.text(kind, in: self), ChatBadge.fill(kind, in: self)))  // not shown: a name in the contrast tests
            pairs.append(("\(kind) pill on card", kind.label(in: self), card))  // not shown: a name in the contrast tests
            pairs.append(("\(kind) label on ground", kind.label(in: self), well))  // not shown: a name in the contrast tests
        }
        return pairs
    }
}

extension ChatComposerField where Accessory == EmptyView {
    /// A composer with nothing above the field.
    public init(text: Binding<String>, placeholder: String, fieldLabel: String, still: Bool = false,
                focused: FocusState<Bool>.Binding? = nil, sendLabel: String? = nil, sendEnabled: Bool = true,
                look: MemberLook? = nil, stop: (() -> Void)? = nil, send: @escaping () -> Void) {
        self.init(text: text, placeholder: placeholder, fieldLabel: fieldLabel, still: still, focused: focused,
                  sendLabel: sendLabel, sendEnabled: sendEnabled, look: look, stop: stop, send: send,
                  accessory: { EmptyView() })
    }
}
