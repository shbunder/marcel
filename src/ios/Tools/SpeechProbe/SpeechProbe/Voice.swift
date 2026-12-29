import AVFoundation
import Foundation

/// Three short answers spoken with Apple's voices on the phone, to judge how Marcel would sound.
struct Answer: Identifiable {
    let id: Int
    let text: String
    let dutch: Bool
}

let answers = [
    Answer(id: 1, text: "Je afspraak bij de tandarts is verzet naar donderdag om half drie.", dutch: true),
    Answer(id: 2, text: "Done. I moved your meeting to tomorrow at ten, and I let Anna know.", dutch: false),
    Answer(id: 3, text: "Ik heb een reminder gezet voor de deadline van vrijdag. Zal ik je morgenvroeg nog even herinneren?", dutch: true),
]

func quality(_ v: AVSpeechSynthesisVoice) -> String {
    switch v.quality {
    case .premium: return "Premium"
    case .enhanced: return "Enhanced"
    default: return "Default"
    }
}

func voices(for language: String) -> [AVSpeechSynthesisVoice] {
    AVSpeechSynthesisVoice.speechVoices()
        .filter { $0.language == language }
        .sorted { ($0.quality.rawValue, $0.name) > ($1.quality.rawValue, $1.name) }
}

func bestVoice(for language: String) -> AVSpeechSynthesisVoice? {
    voices(for: language).first ?? AVSpeechSynthesisVoice(language: language)
}

@MainActor
final class Speaker: ObservableObject {
    private let synthesizer = AVSpeechSynthesizer()

    func speak(_ text: String, voice: AVSpeechSynthesisVoice?) {
        try? AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio)
        try? AVAudioSession.sharedInstance().setActive(true)
        synthesizer.stopSpeaking(at: .immediate)
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = voice
        synthesizer.speak(utterance)
    }

    func stop() { synthesizer.stopSpeaking(at: .immediate) }
}

/// The voices on the phone, for the summary.
func voiceLines() -> [String] {
    ["nl-NL", "nl-BE", "en-US", "en-GB"].map { lang in
        let list = voices(for: lang)
        let names = list.prefix(6).map { "\($0.name) (\(quality($0)))" }.joined(separator: ", ")
        return "\(lang): \(list.count) voices. \(names)"
    }
}
