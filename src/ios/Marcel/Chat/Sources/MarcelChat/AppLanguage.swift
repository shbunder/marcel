import Foundation

/// The language the app speaks now: Dutch on a phone set to Dutch, English on any other (MAR-250). For dates written
/// in words, so a month is in the same language as the sentence around it.
enum AppLanguage {
    static var locale: Locale { Locale(identifier: Bundle.module.preferredLocalizations.first ?? "en") }
    /// MarcelChat's own texts, for the tests that read them in Dutch.
    static var bundle: Bundle { .module }
}
