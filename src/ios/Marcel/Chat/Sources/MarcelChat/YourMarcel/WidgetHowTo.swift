import AvatarKit
import MarcelCore
import MarcelWidget
import PixelKit
import SwiftUI

/// How to put your Marcel on the Home Screen (APP-WIDGET): a row in Settings, and the short screen behind it with the
/// widget as it will look and the three steps to add it. The app cannot add a widget itself; iOS leaves that to the
/// person.
enum WidgetHowTo {
    /// The row in Settings, under "On this phone".
    static func row(_ assistant: Assistant) -> PhoneSheetRow {
        PhoneSheetRow(id: .widget, sign: "square.grid.2x2", title: "Home Screen widget",
                      line: "Ask \(assistant.name) from your Home Screen", opens: true)
    }

    /// The steps, in order: iOS 18's way to add a widget.
    static let steps = [
        "Touch and hold an empty spot on your Home Screen until the apps jiggle.",
        "Tap Edit at the top, then Add Widget.",
        "Search for Marcel, choose “Ask your Marcel”, then tap Add Widget.",
    ]

    /// Under the steps: what the widget does once it is there.
    static func after(_ assistant: Assistant) -> String {
        "Tap it to open your conversation. When you change \(assistant.name)'s name or avatar, the widget changes too."
    }
}

/// The screen behind the row: back, the title, the widget, the steps.
struct WidgetHowToScreen: View {
    var assistant: Assistant
    var back: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        ScrollView {
            WidgetHowToContent(assistant: assistant, back: back)
                .padding(ConnectionMetrics.inset)
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
    }
}

/// What the screen draws, without the scroll view around it (the snapshot tests draw this).
struct WidgetHowToContent: View {
    var assistant: Assistant
    var back: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: "Home Screen widget", subtitle: "Ask \(assistant.name) without opening the app first.",
                         back: back)
            AskWidgetPreview(card: WidgetCard(name: assistant.name, avatar: assistant.avatar))
                .frame(maxWidth: .infinity)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 8) {
                GroupLabel(text: "How to add it")
                RowCard(items: Array(WidgetHowTo.steps.enumerated()).map(Step.init)) { step in
                    StepRow(step: step)
                }
            }
            Text(WidgetHowTo.after(assistant))
                .font(.footnote)
                .foregroundStyle(Neutral.quiet(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 4)
        }
    }

    struct Step: Identifiable {
        var id: Int
        var words: String
        init(_ pair: (offset: Int, element: String)) { (id, words) = (pair.offset + 1, pair.element) }
    }
}

/// One step: its number in a small circle, and what to do.
private struct StepRow: View {
    var step: WidgetHowToContent.Step
    @Environment(\.colorScheme) private var scheme
    @Environment(\.memberLook) private var look

    var body: some View {
        SignedRow(chevron: false) {
            Text("\(step.id)")
                .font(.body.weight(.bold))
                .staysInItsCircle()
                .foregroundStyle(look.buttonText.color)
                .frame(width: 32, height: 32)
                .background(look.button.color, in: Circle())
        } words: {
            Text(step.words)
                .font(.body)
                .foregroundStyle(Neutral.text(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Step \(step.id). \(step.words)")
    }
}
