import AVFoundation
import Foundation
import Speech

/// Whether each recogniser can run on this phone only, per language. Asks the phone; sends nothing.
let probeLocales = ["nl-NL", "nl-BE", "en-US", "en-GB"]

struct LocaleCheck: Identifiable {
    let id: String
    let recognizer: String
    let analyzer: String
    let analyzerModule: String?
    let analyzerInstalled: Bool
    let analyzerDownloadable: Bool
}

@MainActor
final class Availability: ObservableObject {
    @Published var checks: [LocaleCheck] = []
    @Published var permissions = ""
    @Published var downloading: String?
    @Published var message = ""

    func refresh() async {
        let speech: String
        switch SFSpeechRecognizer.authorizationStatus() {
        case .authorized: speech = "allowed"
        case .denied: speech = "denied"
        case .restricted: speech = "restricted"
        default: speech = "not asked yet"
        }
        let mic: String
        switch AVAudioApplication.shared.recordPermission {
        case .granted: mic = "allowed"
        case .denied: mic = "denied"
        default: mic = "not asked yet"
        }
        permissions = "Speech recognition: \(speech). Microphone: \(mic)."
        var out: [LocaleCheck] = []
        for id in probeLocales {
            out.append(await check(id))
        }
        checks = out
    }

    func askPermissions() async {
        _ = await withCheckedContinuation { c in SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0) } }
        _ = await AVAudioApplication.requestRecordPermission()
        await refresh()
    }

    private func check(_ id: String) async -> LocaleCheck {
        let locale = Locale(identifier: id)
        let recognizer: String
        if let r = SFSpeechRecognizer(locale: locale) {
            recognizer = r.supportsOnDeviceRecognition
                ? "on this phone only: YES"
                : "on this phone only: NO (would need Apple's servers)"
        } else {
            recognizer = "does not know this language"
        }
        guard #available(iOS 26, *) else {
            return LocaleCheck(id: id, recognizer: recognizer, analyzer: "needs iOS 26", analyzerModule: nil,
                               analyzerInstalled: false, analyzerDownloadable: false)
        }
        let a = await analyzerCheck(locale)
        return LocaleCheck(id: id, recognizer: recognizer, analyzer: a.text, analyzerModule: a.module,
                           analyzerInstalled: a.installed, analyzerDownloadable: a.downloadable)
    }

    @available(iOS 26, *)
    private func analyzerCheck(_ locale: Locale) async -> (text: String, module: String?, installed: Bool, downloadable: Bool) {
        guard let (module, name) = await analyzerModule(for: locale) else {
            return ("does not know this language (neither SpeechTranscriber nor DictationTranscriber)", nil, false, false)
        }
        let status = await AssetInventory.status(forModules: [module])
        let state: String
        switch status {
        case .installed: state = "model on this phone: YES, runs on this phone only"
        case .supported: state = "model can be downloaded from Apple, not on the phone yet"
        case .downloading: state = "model downloading"
        default: state = "not supported on this phone"
        }
        let available = name == "SpeechTranscriber" && !SpeechTranscriber.isAvailable ? " (SpeechTranscriber not available on this hardware)" : ""
        return ("\(name): \(state)\(available)", name, status == .installed, status == .supported)
    }

    /// Asks Apple to put its speech model for this language on the phone. Downloads a model; sends no voice.
    func download(_ id: String) async {
        guard #available(iOS 26, *) else { return }
        downloading = id
        defer { downloading = nil }
        do {
            guard let (module, _) = await analyzerModule(for: Locale(identifier: id)) else { return }
            if let request = try await AssetInventory.assetInstallationRequest(supporting: [module]) {
                try await request.downloadAndInstall()
            }
            message = "Model for \(id) is on the phone."
        } catch {
            message = "Download for \(id) failed: \(error.localizedDescription)"
        }
        await refresh()
    }
}

/// The speech analyser's module for a language: the main SpeechTranscriber when it knows the language, else the
/// DictationTranscriber.
@available(iOS 26, *)
func analyzerModule(for locale: Locale) async -> (any SpeechModule, String)? {
    if let l = await SpeechTranscriber.supportedLocale(equivalentTo: locale) {
        return (SpeechTranscriber(locale: l, transcriptionOptions: [], reportingOptions: [.volatileResults],
                                  attributeOptions: []), "SpeechTranscriber")
    }
    if let l = await DictationTranscriber.supportedLocale(equivalentTo: locale) {
        return (DictationTranscriber(locale: l, contentHints: [.shortForm], transcriptionOptions: [.punctuation],
                                     reportingOptions: [.volatileResults], attributeOptions: []),
                "DictationTranscriber")
    }
    return nil
}
