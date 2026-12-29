import MarcelCore
import PixelKit
import SwiftUI

/// What Marcel asks the member's yes for, as a card under its reply (MAR-10): the question in the connection's own
/// words, each value the AI chose drawn apart from them, the whole content below, and Yes and No. An answered card
/// says what was answered and has no buttons. Drawn natively; there is no general card system (CARDS-1).
struct ApprovalCard: View {
    var approval: Approval
    var look: MemberLook
    /// The member's name for their assistant.
    var assistant = Assistant.marcel.name
    /// The member's answer is on its way: the buttons wait, so a second tap sends nothing.
    var isSending = false
    var answer: (Bool) -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            PixelText(approval.isOpen ? String(localized: "Needs your yes", bundle: .module) : String(localized: "Asked", bundle: .module),
                      role: .smallLabel)
                .foregroundStyle(Neutral.quiet(scheme).color)
                .accessibilityHidden(true)
            sentence
                .font(.body.weight(.semibold))
                .foregroundStyle(Neutral.text(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityLabel(approval.isOpen ? "\(assistant) asks: \(approval.plainSentence)" : approval.plainSentence)
                .accessibilityAddTraits(.isHeader)
            if !approval.details.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(Array(approval.details.enumerated()), id: \.offset) { _, detail in
                        DetailRow(detail: detail)
                    }
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Neutral.field(scheme).color, in: RoundedRectangle(cornerRadius: 10))
            }
            if let answer = approval.answer {
                AnsweredLine(answer: answer, button: approval.button)
            } else {
                buttons
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Neutral.background(scheme).color, in: RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(edge, lineWidth: approval.isOpen ? 2 : 1))
        .accessibilityElement(children: .contain)
    }

    /// The connection's words as they are, each value between quotes, in its own colour and not bold, so it reads as
    /// something filled in, never as part of the question.
    private var sentence: Text {
        approval.sentence.reduce(Text(verbatim: "")) { text, part in
            switch part {
            case .words(let words): text + Text(verbatim: words)
            case .value(let value):
                text + Text(verbatim: "“\(value)”").fontWeight(.regular).foregroundColor(valueInk)
            }
        }
    }

    private var valueInk: Color { look.sign.mixed(with: Neutral.text(scheme), amount: scheme == .dark ? 0.35 : 0.55).color }

    private var edge: Color {
        approval.isOpen ? look.button.color : Neutral.quiet(scheme).color.opacity(0.4)
    }

    private var buttons: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) { yes; no }
            VStack(alignment: .leading, spacing: 10) { yes; no }
        }
        .disabled(isSending)
        .opacity(isSending ? 0.45 : 1)
    }

    private var yes: some View {
        Button { answer(true) } label: {
            Text(verbatim: approval.button ?? String(localized: "Yes", bundle: .module))
                .font(.body.weight(.bold))
                .foregroundStyle(look.buttonText.color)
                .padding(.horizontal, 22)
                .frame(minHeight: PixelMetrics.minTapTarget)
                .background(look.button.color, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(approval.button.map { String(localized: "\($0), yes", bundle: .module) }
            ?? String(localized: "Yes", bundle: .module))
        .accessibilityHint(String(localized: "\(assistant) does it", bundle: .module))
    }

    private var no: some View {
        Button { answer(false) } label: {
            Text("No", bundle: .module)
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .padding(.horizontal, 22)
                .frame(minHeight: PixelMetrics.minTapTarget)
                .overlay(Capsule().strokeBorder(Neutral.quiet(scheme).color, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityHint(String(localized: "\(assistant) does not do it", bundle: .module))
    }
}

/// One value of the card: its name small and grey, the value whole below it.
private struct DetailRow: View {
    var detail: Approval.Detail

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(verbatim: detail.label)
                .font(.caption)
                .foregroundStyle(Neutral.quiet(scheme).color)
            Text(verbatim: detail.value)
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(detail.label + ": " + detail.value)
    }
}

/// What the member answered, where the buttons were.
private struct AnsweredLine: View {
    var answer: Approval.Answer
    var button: String?

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Image(systemName: symbol)
                .accessibilityHidden(true)
            Text(sentence)
                .fixedSize(horizontal: false, vertical: true)
        }
        .font(.subheadline)
        .foregroundStyle(answer == .notKnown ? Neutral.text(scheme).color : Neutral.quiet(scheme).color)
        .accessibilityElement(children: .combine)
    }

    private var symbol: String {
        switch answer {
        case .yes: "checkmark"
        case .no: "xmark"
        case .notKnown: "questionmark"
        }
    }

    private var sentence: String {
        switch answer {
        case .yes: String(localized: "You said yes.", bundle: .module)
        case .no: String(localized: "You said no.", bundle: .module)
        case .notKnown:
            String(localized: "You said yes, but it is not known whether it was done. It will not be done again.", bundle: .module)
        }
    }
}
