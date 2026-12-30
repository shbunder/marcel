import Foundation

/// The language the app shows: Dutch on a phone set to Dutch, English otherwise (MAR-250). Told to marcel-agent with
/// every request, so the sentences the server writes for the member (errors, job lines, notifications) come in it too.
public enum AppLanguage {
    /// "nl" when the app shows Dutch, otherwise "en". iOS picks it from the phone's languages and the app's own.
    public static var current: String { code(for: Bundle.module.preferredLocalizations) }

    /// The language for the app's languages in the order iOS prefers them.
    static func code(for preferred: [String]) -> String { preferred.first?.hasPrefix("nl") == true ? "nl" : "en" }
}

extension URLRequest {
    /// Tells marcel-agent which language the member reads.
    mutating func sayLanguage() {
        setValue(AppLanguage.current, forHTTPHeaderField: "Accept-Language")
    }
}

/// MarcelCore's own bundle, with its catalog, for the tests that read it.
enum MarcelCoreBundle {
    static var bundle: Bundle { .module }
}
