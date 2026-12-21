import SwiftUI

/// Side inset of the composer strip's content.
private let composerInset: CGFloat = 14

// The chat's composer (ADR-007, wireframe Q1 v10): a rounded text field and a round send button on a white strip with
// a thin line above it. Body text is the system font (Dynamic Type).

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
    /// Above the field, on the strip: what goes with the next message.
    public var accessory: Accessory
    /// The member's own colours. When set, the composer is quiet (ADR-015): the plain background, no lines, the
    /// field a shade of the background, and the send button in the member's button colour with dark text.
    public var look: MemberLook?

    @Environment(\.colorScheme) private var scheme

    public init(text: Binding<String>, placeholder: String, fieldLabel: String, still: Bool = false,
                focused: FocusState<Bool>.Binding? = nil, sendLabel: String = "Send", sendEnabled: Bool = true,
                look: MemberLook? = nil, send: @escaping () -> Void, @ViewBuilder accessory: () -> Accessory) {
        self.look = look
        self.sendLabel = sendLabel
        self.sendEnabled = sendEnabled
        _text = text
        self.placeholder = placeholder
        self.fieldLabel = fieldLabel
        self.still = still
        self.focused = focused
        self.send = send
        self.accessory = accessory()
    }

    var canSend: Bool { sendEnabled && !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    public var body: some View {
        let palette = ChatPalette(scheme)
        VStack(alignment: .leading, spacing: 8) {
            accessory
            bar(palette)
        }
        .padding(.horizontal, composerInset)
        .padding(.vertical, 8)
        .background((look == nil ? palette.card : Neutral.background(scheme)).color)
        .overlay(alignment: .top) {
            if look == nil { Rectangle().fill(palette.line.color).frame(height: 1) }
        }
    }

    private var fieldFill: PixelColor { look == nil ? ChatPalette(scheme).well : Neutral.field(scheme) }
    private var fieldBorder: Color { look == nil ? ChatPalette(scheme).line.color : .clear }

    private func sendFill(_ palette: ChatPalette) -> PixelColor {
        guard canSend else { return look == nil ? palette.well : Neutral.field(scheme) }
        return look?.button ?? palette.accent
    }

    private func sendInk(_ palette: ChatPalette) -> PixelColor {
        guard canSend else { return look == nil ? palette.muted : Neutral.quiet(scheme) }
        return look?.buttonText ?? palette.onAccent
    }

    private func bar(_ palette: ChatPalette) -> some View {
        HStack(alignment: .bottom, spacing: 8) {
            field(palette)
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: PixelMetrics.minTapTarget, alignment: .leading)
                .background(fieldFill.color, in: RoundedRectangle(cornerRadius: 22, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 22, style: .continuous)
                    .strokeBorder(fieldBorder, lineWidth: 1))
            Button(action: send) {
                Image(systemName: "arrow.up")
                    .font(.body.weight(.bold))
                    // It grows with the text until the circle is full.
                    .dynamicTypeSize(...DynamicTypeSize.accessibility1)
                    .foregroundStyle(sendInk(palette).color)
                    .frame(width: PixelMetrics.minTapTarget, height: PixelMetrics.minTapTarget)
                    .background(sendFill(palette).color, in: Circle())
                    .overlay(Circle().strokeBorder(canSend ? Color.clear : fieldBorder, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .disabled(!canSend)
            .accessibilityLabel(sendLabel)
        }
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
        .tint((look?.sign ?? palette.accent).color)
        .accessibilityLabel(fieldLabel)
    }
}

extension ChatComposerField where Accessory == EmptyView {
    /// A composer with nothing above the field.
    public init(text: Binding<String>, placeholder: String, fieldLabel: String, still: Bool = false,
                focused: FocusState<Bool>.Binding? = nil, sendLabel: String = "Send", sendEnabled: Bool = true,
                look: MemberLook? = nil, send: @escaping () -> Void) {
        self.init(text: text, placeholder: placeholder, fieldLabel: fieldLabel, still: still, focused: focused,
                  sendLabel: sendLabel, sendEnabled: sendEnabled, look: look, send: send, accessory: { EmptyView() })
    }
}
