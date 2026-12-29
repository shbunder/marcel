import AVFoundation
import SwiftUI

/// A throwaway test for MAR-318: can Dutch, English and mixed speech become text on this iPhone only, how well,
/// how fast, and how do Apple's voices sound. No audio is kept, nothing is sent, there is no network code.
@main
struct SpeechProbeApp: App {
    var body: some Scene {
        WindowGroup { ContentView() }
    }
}

@MainActor
final class Probe: ObservableObject {
    @Published var runs: [Run] = []
    @Published var engine: Engine = .recognizer
    @Published var dutch = "nl-BE"
    @Published var english = "en-US"
    @Published var mixedInDutch = true
    @Published var silence = 0.8
    @Published var current: Sentence?
    @Published var roundRunning = false
    @Published var voiceList: [String] = ["(loading)"]
    let listener = Listener()
    let availability = Availability()

    func locale(for s: Sentence) -> String {
        switch s.group {
        case .dutch: return dutch
        case .english: return english
        case .mixed: return mixedInDutch ? dutch : english
        }
    }

    func one(_ s: Sentence) async {
        current = s
        runs.append(await listener.listen(to: s, engine: engine, locale: locale(for: s), silence: silence))
    }

    func round() async {
        roundRunning = true
        defer { roundRunning = false; current = nil }
        for s in sentences {
            guard roundRunning else { return }
            await one(s)
            try? await Task.sleep(for: .seconds(1.5))
        }
    }

    /// Apple's voice reads every sentence into both recognisers. For the simulator; prints the summary.
    func selfTest() async {
        roundRunning = true
        defer { roundRunning = false; current = nil }
        for engine in Engine.allCases {
            for s in sentences {
                current = s
                FileHandle.standardError.write(Data("self-test \(engine.short) \(s.id)\n".utf8))
                runs.append(await listener.selfTest(s, engine: engine, locale: locale(for: s)))
            }
        }
    }

    var summaryText: String {
        summary(runs: runs, availability: availability.checks.map { "\($0.id): older recogniser \($0.recognizer); speech analyser \($0.analyzer)" },
                silence: silence, voices: voiceList)
    }
}

struct ContentView: View {
    @StateObject private var probe = Probe()

    var body: some View {
        TabView {
            PhoneOnlyView(availability: probe.availability).tabItem { Label("Phone only", systemImage: "iphone") }
            ReadView(probe: probe, listener: probe.listener).tabItem { Label("Read aloud", systemImage: "mic") }
            VoiceView().tabItem { Label("Voice", systemImage: "speaker.wave.2") }
            ResultsView(probe: probe).tabItem { Label("Results", systemImage: "list.bullet.clipboard") }
        }
        .task {
            await probe.availability.refresh()
            Task { probe.voiceList = await Task.detached { voiceLines() }.value }
            let args = ProcessInfo.processInfo.arguments
            if let i = args.firstIndex(of: "-english"), i + 1 < args.count { probe.english = args[i + 1] }
            if args.contains("-selftest") {
                await probe.selfTest()
                FileHandle.standardError.write(Data("=== SUMMARY START ===\n\(probe.summaryText)\n=== SUMMARY END ===\n".utf8))
            }
        }
    }
}

struct PhoneOnlyView: View {
    @ObservedObject var availability: Availability

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text("\(phoneModel()), iOS \(UIDevice.current.systemVersion)")
                    Text(availability.permissions)
                    Button("Allow speech recognition and the microphone") {
                        Task { await availability.askPermissions() }
                    }
                }
                ForEach(availability.checks) { c in
                    Section(c.id) {
                        LabeledContent("Older recogniser", value: c.recognizer)
                        LabeledContent("Speech analyser", value: c.analyzer)
                        if c.analyzerDownloadable {
                            Button(availability.downloading == c.id ? "Downloading…" : "Download Apple's model for \(c.id)") {
                                Task { await availability.download(c.id) }
                            }
                            .disabled(availability.downloading != nil)
                        }
                    }
                }
                if !availability.message.isEmpty { Text(availability.message).font(.footnote) }
                Section {
                    Text("A download fetches Apple's speech model onto the phone. It sends no voice. The app itself has no network code and keeps no audio.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("On this phone only?")
            .refreshable { await availability.refresh() }
        }
    }
}

struct ReadView: View {
    @ObservedObject var probe: Probe
    @ObservedObject var listener: Listener

    var body: some View {
        NavigationStack {
            List {
                Section("Settings") {
                    Picker("Recogniser", selection: $probe.engine) {
                        ForEach(Engine.allCases) { Text($0.rawValue).tag($0) }
                    }
                    Picker("Dutch", selection: $probe.dutch) {
                        Text("Belgium (nl-BE)").tag("nl-BE")
                        Text("Netherlands (nl-NL)").tag("nl-NL")
                    }
                    Picker("English", selection: $probe.english) {
                        Text("US (en-US)").tag("en-US")
                        Text("UK (en-GB)").tag("en-GB")
                    }
                    Picker("Mixed sentences in", selection: $probe.mixedInDutch) {
                        Text("Dutch").tag(true)
                        Text("English").tag(false)
                    }
                    Picker("Silence before it decides you are done", selection: $probe.silence) {
                        ForEach([0.6, 0.8, 1.0, 1.5], id: \.self) { Text(seconds($0)).tag($0) }
                    }
                }
                .disabled(probe.roundRunning)
                Section {
                    if let s = probe.current {
                        Text("Read aloud (\(s.id) of 10, \(s.group.rawValue)):").font(.caption)
                        Text(s.text).font(.title2.bold())
                        ProgressView(value: Double(max(listener.level + 80, 0)), total: 80)
                            .tint(listener.listening ? .green : .gray)
                        Text(listener.partial.isEmpty ? " " : listener.partial).foregroundStyle(.secondary)
                        Text(listener.status).font(.footnote)
                        if listener.listening {
                            Button("I am done (it did not notice)") { listener.endByButton() }
                        }
                    }
                    if probe.roundRunning {
                        Button("Stop the round", role: .destructive) { probe.roundRunning = false }
                    } else {
                        Button("Start the round: 10 sentences, hands-free") { Task { await probe.round() } }
                            .font(.headline)
                    }
                }
                Section("Or one sentence") {
                    ForEach(sentences) { s in
                        Button { Task { await probe.one(s) } } label: {
                            VStack(alignment: .leading) {
                                Text("\(s.id). \(s.text)")
                                Text(s.group.rawValue).font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        .disabled(probe.roundRunning || listener.listening)
                    }
                }
                #if targetEnvironment(simulator)
                Section("Simulator only") {
                    Button("Self-test: Apple's voice reads all sentences") { Task { await probe.selfTest() } }
                        .disabled(probe.roundRunning)
                }
                #endif
            }
            .navigationTitle("Read aloud")
        }
    }
}

struct VoiceView: View {
    @StateObject private var speaker = Speaker()
    @State private var dutchVoices: [AVSpeechSynthesisVoice] = []
    @State private var englishVoices: [AVSpeechSynthesisVoice] = []
    @State private var dutchVoice = ""
    @State private var englishVoice = ""

    var body: some View {
        NavigationStack {
            List {
                Section("Voices") {
                    Picker("Dutch voice", selection: $dutchVoice) {
                        ForEach(dutchVoices, id: \.identifier) { Text("\($0.name), \($0.language), \(quality($0))").tag($0.identifier) }
                    }
                    Picker("English voice", selection: $englishVoice) {
                        ForEach(englishVoices, id: \.identifier) { Text("\($0.name), \($0.language), \(quality($0))").tag($0.identifier) }
                    }
                }
                Section("Three answers") {
                    ForEach(answers) { a in
                        Button {
                            speaker.speak(a.text, voice: AVSpeechSynthesisVoice(identifier: a.dutch ? dutchVoice : englishVoice))
                        } label: {
                            Label(a.text, systemImage: "play.circle")
                        }
                    }
                    Button("Stop") { speaker.stop() }
                }
                Section {
                    Text("Better voices: Settings → Accessibility → Spoken Content → Voices → Dutch or English → download an Enhanced or Premium voice, then come back here.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Marcel's voice")
            .task {
                // Apple's voice list can take seconds; it must not hold up the screen.
                let (nl, en) = await Task.detached {
                    (voices(for: "nl-BE") + voices(for: "nl-NL"), voices(for: "en-US") + voices(for: "en-GB"))
                }.value
                dutchVoices = nl
                englishVoices = en
                if dutchVoice.isEmpty { dutchVoice = nl.first?.identifier ?? "" }
                if englishVoice.isEmpty { englishVoice = en.first?.identifier ?? "" }
            }
        }
    }
}

struct ResultsView: View {
    @ObservedObject var probe: Probe
    @State private var copied = false

    var body: some View {
        NavigationStack {
            ScrollView {
                Text(probe.summaryText)
                    .font(.system(.footnote, design: .monospaced))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding()
            }
            .navigationTitle("Results")
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    Button(copied ? "Copied" : "Copy all") {
                        UIPasteboard.general.string = probe.summaryText
                        copied = true
                    }
                }
                ToolbarItem(placement: .cancellationAction) {
                    Button("Clear", role: .destructive) { probe.runs = []; copied = false }
                }
            }
        }
    }
}
