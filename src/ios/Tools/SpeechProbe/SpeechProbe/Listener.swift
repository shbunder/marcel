import AVFoundation
import Foundation
import Speech

struct ProbeError: LocalizedError {
    let errorDescription: String?
    init(_ text: String) { errorDescription = text }
}

/// One sentence's recognition. Audio goes in buffer by buffer and is dropped after it; nothing is written down.
protocol Transcription: AnyObject {
    var module: String { get }
    /// Called from the audio thread.
    func append(_ buffer: AVAudioPCMBuffer)
    func finish() async throws -> String
}

// MARK: - The older recogniser, forced to stay on the phone

final class RecognizerTranscription: Transcription {
    let module = "SFSpeechRecognizer"
    private let request = SFSpeechAudioBufferRecognitionRequest()
    private var task: SFSpeechRecognitionTask?
    private var latest = ""
    private var final: Result<String, Error>?
    private var waiting: CheckedContinuation<String, Error>?
    private let onPartial: (String) -> Void
    private let onEndedByItself: () -> Void
    private var finishing = false

    init(locale: Locale, onPartial: @escaping (String) -> Void, onEndedByItself: @escaping () -> Void) throws {
        guard let recognizer = SFSpeechRecognizer(locale: locale) else {
            throw ProbeError("The older recogniser does not know \(locale.identifier).")
        }
        guard recognizer.supportsOnDeviceRecognition else {
            throw ProbeError("The older recogniser cannot run \(locale.identifier) on this phone only. Not tried: it would send the voice to Apple.")
        }
        self.onPartial = onPartial
        self.onEndedByItself = onEndedByItself
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        request.addsPunctuation = true
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            DispatchQueue.main.async { self?.handle(result, error) }
        }
    }

    private func handle(_ result: SFSpeechRecognitionResult?, _ error: Error?) {
        if let result {
            latest = result.bestTranscription.formattedString
            onPartial(latest)
            if result.isFinal {
                if !finishing { onEndedByItself() }
                settle(.success(latest))
            }
        }
        if let error {
            settle(latest.isEmpty ? .failure(error) : .success(latest))
        }
    }

    private func settle(_ r: Result<String, Error>) {
        guard final == nil else { return }
        final = r
        waiting?.resume(with: r)
        waiting = nil
    }

    func append(_ buffer: AVAudioPCMBuffer) { request.append(buffer) }

    @MainActor
    func finish() async throws -> String {
        finishing = true
        request.endAudio()
        if let final { return try final.get() }
        return try await withCheckedThrowingContinuation { c in
            waiting = c
            DispatchQueue.main.asyncAfter(deadline: .now() + 10) { [weak self] in
                self?.settle(.failure(ProbeError("No final text within 10 s.")))
                self?.task?.cancel()
            }
        }
    }
}

// MARK: - The speech analyser of iOS 26, which runs on the phone only

@available(iOS 26, *)
final class AnalyzerTranscription: Transcription {
    let module: String
    private let analyzer: SpeechAnalyzer
    private let format: AVAudioFormat
    private let input: AsyncStream<AnalyzerInput>.Continuation
    private var converter: AVAudioConverter?
    private let results: Task<String, Error>

    static func make(locale: Locale, onPartial: @escaping @Sendable (String) -> Void) async throws -> AnalyzerTranscription {
        guard let (module, name) = await analyzerModule(for: locale) else {
            throw ProbeError("The speech analyser does not know \(locale.identifier).")
        }
        guard await AssetInventory.status(forModules: [module]) == .installed else {
            throw ProbeError("Apple's model for \(locale.identifier) is not on the phone yet. Download it on the first tab.")
        }
        guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [module]) else {
            throw ProbeError("The speech analyser gave no audio format.")
        }
        let analyzer = SpeechAnalyzer(modules: [module])
        try await analyzer.prepareToAnalyze(in: format)
        let (stream, input) = AsyncStream<AnalyzerInput>.makeStream()
        let results = Task<String, Error> {
            var done = ""
            if let t = module as? SpeechTranscriber {
                for try await r in t.results {
                    let text = String(r.text.characters)
                    if r.isFinal { done += text; onPartial(done) } else { onPartial(done + text) }
                }
            } else if let t = module as? DictationTranscriber {
                for try await r in t.results {
                    let text = String(r.text.characters)
                    if r.isFinal { done += text; onPartial(done) } else { onPartial(done + text) }
                }
            }
            return done.trimmingCharacters(in: .whitespaces)
        }
        try await analyzer.start(inputSequence: stream)
        return AnalyzerTranscription(module: name, analyzer: analyzer, format: format, input: input, results: results)
    }

    private init(module: String, analyzer: SpeechAnalyzer, format: AVAudioFormat,
                 input: AsyncStream<AnalyzerInput>.Continuation, results: Task<String, Error>) {
        self.module = module
        self.analyzer = analyzer
        self.format = format
        self.input = input
        self.results = results
    }

    func append(_ buffer: AVAudioPCMBuffer) {
        guard let converted = convert(buffer) else { return }
        input.yield(AnalyzerInput(buffer: converted))
    }

    private func convert(_ buffer: AVAudioPCMBuffer) -> AVAudioPCMBuffer? {
        if buffer.format == format { return buffer }
        if converter == nil || converter?.inputFormat != buffer.format {
            converter = AVAudioConverter(from: buffer.format, to: format)
            converter?.primeMethod = .none
        }
        guard let converter else { return nil }
        let capacity = AVAudioFrameCount(Double(buffer.frameLength) * format.sampleRate / buffer.format.sampleRate) + 16
        guard let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: capacity) else { return nil }
        var given = false
        var error: NSError?
        converter.convert(to: out, error: &error) { _, status in
            if given { status.pointee = .noDataNow; return nil }
            given = true
            status.pointee = .haveData
            return buffer
        }
        return error == nil ? out : nil
    }

    func finish() async throws -> String {
        input.finish()
        try await analyzer.finalizeAndFinishThroughEndOfInput()
        return try await results.value
    }
}

// MARK: - Listening, and noticing the end of a sentence by itself

/// Notices the end of a sentence from the loudness alone: speech is louder than the room's quiet; the sentence has
/// ended after `silence` seconds without speech.
struct EndDetector {
    var silence: Double
    private(set) var floor: Float?
    private(set) var speechStarted = false
    private(set) var lastVoice: Double?
    private var loudInARow = 0
    private var start: Double?

    init(silence: Double) { self.silence = silence }

    /// Returns why the sentence ended, or nil while it goes on.
    mutating func feed(level db: Float, at now: Double) -> EndReason? {
        if start == nil { start = now }
        guard let floor else { self.floor = db; return nil }
        let loud = db > max(floor + 12, -55)
        if loud {
            loudInARow += 1
            if loudInARow >= 3 { speechStarted = true }
            if speechStarted { lastVoice = now }
        } else {
            loudInARow = 0
            // The room's quiet follows down fast and up slowly.
            self.floor = db < floor ? db : floor + (db - floor) * 0.02
        }
        if let lastVoice, speechStarted, !loud, now - lastVoice >= silence { return .silence }
        if !speechStarted, now - (start ?? now) > 8 { return .noSpeech }
        if now - (start ?? now) > 20 { return .timeLimit }
        return nil
    }
}

@MainActor
final class Listener: ObservableObject {
    @Published var partial = ""
    @Published var level: Float = -80
    @Published var listening = false
    @Published var status = ""

    private let audio = AVAudioEngine()
    private var detector = EndDetector(silence: 0.8)
    private var ended: CheckedContinuation<EndReason, Never>?

    /// The member says the sentence is over.
    func endByButton() { end(.button) }

    private func end(_ reason: EndReason) {
        ended?.resume(returning: reason)
        ended = nil
    }

    private func makeTranscription(_ engine: Engine, _ locale: Locale) async throws -> Transcription {
        let onPartial: @Sendable (String) -> Void = { [weak self] text in
            Task { @MainActor in self?.partial = text }
        }
        switch engine {
        case .recognizer:
            return try RecognizerTranscription(locale: locale, onPartial: onPartial,
                                               onEndedByItself: { [weak self] in self?.end(.recognizer) })
        case .analyzer:
            guard #available(iOS 26, *) else { throw ProbeError("The speech analyser needs iOS 26.") }
            return try await AnalyzerTranscription.make(locale: locale, onPartial: onPartial)
        }
    }

    func listen(to sentence: Sentence, engine: Engine, locale: String, silence: Double) async -> Run {
        partial = ""
        status = "Getting ready…"
        let t: Transcription
        do {
            let session = AVAudioSession.sharedInstance()
            try session.setCategory(.playAndRecord, mode: .default, options: [.defaultToSpeaker])
            try session.setActive(true)
            t = try await makeTranscription(engine, Locale(identifier: locale))
        } catch {
            status = error.localizedDescription
            return Run(sentence: sentence, engine: engine, locale: locale, module: "-", heard: "", delay: nil,
                       ended: .noSpeech, error: error.localizedDescription)
        }
        detector = EndDetector(silence: silence)
        let input = audio.inputNode
        let format = input.outputFormat(forBus: 0)
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buffer, _ in
            t.append(buffer)
            let db = loudness(buffer)
            let now = CACurrentMediaTime()
            DispatchQueue.main.async { self?.heard(db, at: now) }
        }
        let reason: EndReason
        do {
            audio.prepare()
            try audio.start()
            listening = true
            status = "Listening… read the sentence aloud, then stop talking."
            reason = await withCheckedContinuation { ended = $0 }
        } catch {
            input.removeTap(onBus: 0)
            return Run(sentence: sentence, engine: engine, locale: locale, module: t.module, heard: "", delay: nil,
                       ended: .noSpeech, error: "The microphone did not start: \(error.localizedDescription)")
        }
        let lastWord = detector.lastVoice ?? CACurrentMediaTime()
        audio.stop()
        input.removeTap(onBus: 0)
        listening = false
        status = "Making the final text…"
        do {
            let heard = try await t.finish()
            let delay = CACurrentMediaTime() - lastWord
            partial = heard
            status = ""
            return Run(sentence: sentence, engine: engine, locale: locale, module: t.module, heard: heard,
                       delay: reason == .noSpeech ? nil : delay, ended: reason, error: nil)
        } catch {
            status = error.localizedDescription
            return Run(sentence: sentence, engine: engine, locale: locale, module: t.module, heard: partial,
                       delay: nil, ended: reason, error: error.localizedDescription)
        }
    }

    private func heard(_ db: Float, at now: Double) {
        level = db
        guard listening, let reason = detector.feed(level: db, at: now) else { return }
        end(reason)
    }

    /// For the simulator, which has nobody to read aloud: Apple's own voice reads the sentence straight into the
    /// recogniser, in memory. Tests that the parts work; says nothing about a person's voice or the end of a sentence.
    func selfTest(_ sentence: Sentence, engine: Engine, locale: String) async -> Run {
        partial = ""
        status = "Self-test: Apple's voice reads sentence \(sentence.id)…"
        do {
            let t = try await makeTranscription(engine, Locale(identifier: locale))
            for buffer in await synthesize(sentence.text, language: locale) { t.append(buffer) }
            let start = CACurrentMediaTime()
            let heard = try await t.finish()
            status = ""
            return Run(sentence: sentence, engine: engine, locale: locale, module: t.module, heard: heard,
                       delay: CACurrentMediaTime() - start, ended: .selfTest, error: nil)
        } catch {
            status = error.localizedDescription
            return Run(sentence: sentence, engine: engine, locale: locale, module: "-", heard: "", delay: nil,
                       ended: .selfTest, error: error.localizedDescription)
        }
    }
}

private let synthesizer = AVSpeechSynthesizer()

@MainActor
private func synthesize(_ text: String, language: String) async -> [AVAudioPCMBuffer] {
    let utterance = AVSpeechUtterance(string: text)
    // Not the voice list: in the simulator it never answers.
    utterance.voice = AVSpeechSynthesisVoice(language: language)
    return await withCheckedContinuation { c in
        var buffers: [AVAudioPCMBuffer] = []
        var done = false
        synthesizer.write(utterance) { buffer in
            guard !done else { return }
            guard let pcm = buffer as? AVAudioPCMBuffer, pcm.frameLength > 0 else {
                done = true
                c.resume(returning: buffers)
                return
            }
            buffers.append(pcm)
        }
    }
}

/// Loudness of a buffer in decibels (0 is the loudest).
private func loudness(_ buffer: AVAudioPCMBuffer) -> Float {
    guard let data = buffer.floatChannelData?[0], buffer.frameLength > 0 else { return -80 }
    var sum: Float = 0
    for i in 0..<Int(buffer.frameLength) { sum += data[i] * data[i] }
    let rms = (sum / Float(buffer.frameLength)).squareRoot()
    return max(20 * log10(max(rms, 1e-7)), -80)
}
