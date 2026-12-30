import AppIntents
import MarcelChat

/// "Ask Marcel" (MAR-235): for Siri, the Shortcuts app and the Action button. It asks what to say when it was not
/// given, opens the app, and leaves the words in `AskInbox`; the conversation puts them in the message box. It sends
/// nothing: the member sees what Siri heard and taps send. Behind Face ID and pairing like everything else.
struct AskMarcelIntent: AppIntent {
    static let title = LocalizedStringResource("Ask Marcel")
    static let description = IntentDescription(
        LocalizedStringResource("Opens your conversation with what you said in the message box, ready to send."))
    static let openAppWhenRun = true

    @Parameter(title: LocalizedStringResource("Question"),
               requestValueDialog: IntentDialog(LocalizedStringResource("What do you want to ask?")))
    var question: String

    init() {}

    init(question: String) {
        self.question = question
    }

    @MainActor
    func perform() async throws -> some IntentResult {
        AskInbox.shared.ask(question)
        return .result()
    }
}

/// Offers "Ask Marcel" to Siri and Spotlight without any set-up, and to the Action button's Shortcut choice.
struct MarcelShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: AskMarcelIntent(),
                    phrases: ["Ask \(.applicationName)", "Message \(.applicationName)", "Tell \(.applicationName)"],
                    shortTitle: LocalizedStringResource("Ask Marcel"), systemImageName: "bubble.left.fill")
    }
}
