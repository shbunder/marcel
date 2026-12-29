import Foundation
import UIKit

/// What the test reads aloud, what it measures, and the summary the owner copies back. No audio is kept anywhere:
/// a run holds only the words that came out and the times.

enum Group: String, CaseIterable {
    case dutch = "Dutch", english = "English", mixed = "Mixed"
}

struct Sentence: Identifiable, Hashable {
    let id: Int
    let text: String
    let group: Group
}

let sentences: [Sentence] = [
    Sentence(id: 1, text: "Wat staat er morgen op mijn agenda", group: .dutch),
    Sentence(id: 2, text: "Herinner me eraan om vanavond de vuilnisbak buiten te zetten", group: .dutch),
    Sentence(id: 3, text: "Stuur een bericht naar mama dat ik wat later thuis ben", group: .dutch),
    Sentence(id: 4, text: "Hoe laat begint de zwemles van de kinderen op zaterdag", group: .dutch),
    Sentence(id: 5, text: "What is on my calendar for tomorrow afternoon", group: .english),
    Sentence(id: 6, text: "Remind me to call the dentist on Monday morning", group: .english),
    Sentence(id: 7, text: "Can you read me the last email from my brother", group: .english),
    Sentence(id: 8, text: "Kun je mijn meeting van morgen verzetten", group: .mixed),
    Sentence(id: 9, text: "Zet een reminder voor de deadline van dat project", group: .mixed),
    Sentence(id: 10, text: "Check even of mijn flight naar Londen nog on time is", group: .mixed),
]

enum Engine: String, CaseIterable, Identifiable {
    case recognizer = "Older recogniser (iOS 18)"
    case analyzer = "Speech analyser (iOS 26)"
    var id: String { rawValue }
    var short: String { self == .recognizer ? "recogniser" : "analyser" }
}

enum EndReason: String {
    case silence = "noticed by itself"
    case recognizer = "recogniser stopped by itself"
    case button = "needed the button"
    case noSpeech = "heard no speech"
    case timeLimit = "time limit"
    case selfTest = "self-test"
}

struct Run: Identifiable {
    let id = UUID()
    let sentence: Sentence
    let engine: Engine
    let locale: String
    let module: String
    let heard: String
    let delay: Double?
    let ended: EndReason
    let error: String?
    var selfTest: Bool { ended == .selfTest }

    var wrong: Double { WordError.rate(expected: sentence.text, heard: heard) }

    /// The phone ended too early: words at the end of the sentence are missing.
    var cutOff: Bool {
        let want = WordError.words(sentence.text), got = WordError.words(heard)
        guard let last = want.last, error == nil else { return false }
        return got.count < want.count - 1 && !got.suffix(3).contains(last)
    }
}

func percent(_ x: Double) -> String { String(format: "%.0f%%", x * 100) }
func seconds(_ x: Double) -> String { String(format: "%.2f s", x) }

func median(_ xs: [Double]) -> Double? {
    guard !xs.isEmpty else { return nil }
    let s = xs.sorted()
    return s.count % 2 == 1 ? s[s.count / 2] : (s[s.count / 2 - 1] + s[s.count / 2]) / 2
}

func phoneModel() -> String {
    var info = utsname()
    uname(&info)
    let machine = withUnsafeBytes(of: &info.machine) { raw in
        String(decoding: raw.prefix { $0 != 0 }, as: UTF8.self)
    }
    return machine
}

/// The text the owner copies and sends back. Words and numbers only.
func summary(runs: [Run], availability: [String], silence: Double, voices: [String]) -> String {
    var lines = ["SpeechProbe results (MAR-318)",
                 "Phone: \(phoneModel()), iOS \(UIDevice.current.systemVersion)",
                 "Silence before the phone decides you are done: \(seconds(silence))", "",
                 "ON THIS PHONE ONLY"] + availability + [""]
    let real = runs.filter { !$0.selfTest }
    lines.append("READ ALOUD (\(real.count) runs)")
    lines += totals(real)
    let tests = runs.filter(\.selfTest)
    if !tests.isEmpty {
        lines += ["", "SELF-TEST WITH APPLE'S VOICE (\(tests.count) runs, not a person)"]
        lines += totals(tests)
    }
    lines += ["", "VOICES"] + voices + ["", "EACH RUN"]
    for r in runs {
        let delay = r.delay.map(seconds) ?? "-"
        let what = r.error.map { "ERROR \($0)" } ?? "\"\(r.heard)\""
        lines.append("\(r.sentence.id) \(r.sentence.group.rawValue) | \(r.engine.short) \(r.locale) \(r.module) | "
                     + "\(r.error == nil ? percent(r.wrong) : "-") wrong | \(delay) | \(r.ended.rawValue)\(r.cutOff ? " | CUT OFF" : "") | \(what)")
    }
    return lines.joined(separator: "\n")
}

private func totals(_ runs: [Run]) -> [String] {
    var lines: [String] = []
    for engine in Engine.allCases {
        let mine = runs.filter { $0.engine == engine && $0.error == nil }
        guard !mine.isEmpty else { continue }
        lines.append("\(engine.rawValue):")
        for group in Group.allCases {
            let g = mine.filter { $0.sentence.group == group }
            guard !g.isEmpty else { continue }
            let wrongWords = g.map { WordError.distance(WordError.words($0.sentence.text), WordError.words($0.heard)) }
                .reduce(0, +)
            let allWords = g.map { WordError.words($0.sentence.text).count }.reduce(0, +)
            let langs = Set(g.map(\.locale)).sorted().joined(separator: ", ")
            lines.append("  \(group.rawValue) (\(langs)): \(wrongWords) of \(allWords) words wrong = "
                         + "\(percent(Double(wrongWords) / Double(allWords))), \(g.count) sentences")
        }
        let delays = mine.compactMap(\.delay)
        if let m = median(delays), let worst = delays.max() {
            lines.append("  Delay from your last word to the final text: median \(seconds(m)), slowest \(seconds(worst))")
        }
        let live = mine.filter { !$0.selfTest }
        if !live.isEmpty {
            let byItself = live.filter { $0.ended == .silence || $0.ended == .recognizer }.count
            let cut = live.filter(\.cutOff).count
            lines.append("  Noticed the end by itself: \(byItself) of \(live.count); cut off too early: \(cut)")
        }
    }
    let failed = runs.filter { $0.error != nil }
    if !failed.isEmpty { lines.append("  Runs that failed: \(failed.count)") }
    return lines
}
