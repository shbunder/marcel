import MarcelCore
import PixelKit
import SwiftUI

/// What the member's Marcel remembers (MAR-240, ADR-030): the Memory page of "Your Marcel", and the page of one note,
/// with where it was learned and "Forget this". Read from the home server each time a page opens; the phone keeps none.
@MainActor
@Observable
public final class MemoryModel {
    public enum Phase: Equatable, Sendable {
        case loading
        case loaded
        /// What went wrong, in plain words.
        case failed(String)
    }

    /// One note's page.
    public enum NotePhase: Equatable, Sendable {
        case loading
        case shown(MemoryNote)
        case failed(String)
    }

    public private(set) var groups: [MemoryGroup] = []
    public private(set) var phase = Phase.loading
    /// The page of each note opened, by its name.
    public private(set) var notes: [String: NotePhase] = [:]
    /// The note being forgotten now.
    public private(set) var forgetting: String?
    /// Why the last "Forget this" did not go through; nil when it did.
    public private(set) var forgetProblem: String?
    /// The backend no longer knows this phone. The app goes back to the welcome screen.
    public private(set) var signedOut = false

    @ObservationIgnored private let client: any MemoryClient

    public init(client: any MemoryClient) { self.client = client }

    /// The member's notes, in their groups. What was shown stays while they load again.
    public func load() async {
        if groups.isEmpty { phase = .loading }
        do {
            groups = try await client.groups()
            phase = .loaded
        } catch {
            phase = .failed(sentence(error))
        }
    }

    /// One note whole, for its page.
    public func open(_ name: String) async {
        if case .shown = notes[name] {} else { notes[name] = .loading }
        forgetProblem = nil
        do {
            notes[name] = .shown(try await client.note(name))
        } catch {
            notes[name] = .failed(sentence(error))
        }
    }

    /// "Forget this": the note is deleted on the home server and taken off the page. True when it is gone, also when
    /// another phone forgot it first.
    public func forget(_ name: String) async -> Bool {
        guard forgetting == nil else { return false }
        forgetting = name
        forgetProblem = nil
        defer { forgetting = nil }
        do {
            try await client.forget(name)
        } catch MemoryError.gone {
            // Gone already: what the member asked for.
        } catch {
            forgetProblem = sentence(error)
            return false
        }
        notes[name] = nil
        groups = groups.compactMap { group in
            let left = group.notes.filter { $0.name != name }
            return left.isEmpty ? nil : MemoryGroup(title: group.title, notes: left)
        }
        return true
    }

    private func sentence(_ error: any Error) -> String {
        let known = error as? MemoryError ?? .unexpected(0)
        if known == .signedOut { signedOut = true }
        return known.sentence
    }
}

/// A row of the Memory page: one note's line. Its name is unique in the member's memory.
extension MemoryLine: Identifiable {
    public var id: String { name }
}

/// The Memory page: the notes, one line each, in their groups, the ones under no heading first without a label.
struct MemoryContent: View {
    var model: MemoryModel
    var back: () -> Void
    var open: (String) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: String(localized: "Memory", bundle: .module), back: back)
            switch model.phase {
            case .loading:
                ProgressView().controlSize(.small).frame(maxWidth: .infinity, alignment: .leading)
            case .failed(let sentence):
                WarningBox(text: sentence)
                WideButton(title: String(localized: "Try again", bundle: .module), isMain: true) { Task { await model.load() } }
            case .loaded where model.groups.isEmpty:
                Text("Nothing remembered yet.", bundle: .module)
                    .foregroundStyle(Neutral.quiet(scheme).color)
            case .loaded:
                ForEach(Array(model.groups.enumerated()), id: \.offset) { _, group in
                    VStack(alignment: .leading, spacing: 8) {
                        if let title = group.title { GroupLabel(text: title) }
                        RowCard(items: group.notes) { note in
                            ValueRow(title: note.line, value: "") { open(note.name) }
                        }
                    }
                }
            }
        }
    }
}

struct MemoryScreen: View {
    var model: MemoryModel
    var back: () -> Void
    var open: (String) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        ScrollView {
            MemoryContent(model: model, back: back, open: open)
                .padding(ConnectionMetrics.inset)
        }
        .refreshable { await model.load() }
        .task { await model.load() }
        .screenFrame(scheme)
    }
}

/// One note: what it says, where and when it was learned, the way to that place in the conversation, and "Forget
/// this" at the bottom.
struct NoteContent: View {
    var model: MemoryModel
    var name: String
    var back: () -> Void
    /// Closes "Your Marcel" and shows the reply that wrote the note. Nil: no such button (a side chat, or no place known).
    var show: ((MemoryNote) -> Void)?
    @Environment(\.colorScheme) private var scheme
    @Environment(\.timeZone) private var timeZone

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            switch model.notes[name] ?? .loading {
            case .loading:
                BackButton(action: back)
                ProgressView().controlSize(.small).frame(maxWidth: .infinity, alignment: .leading)
            case .failed(let sentence):
                BackButton(action: back)
                WarningBox(text: sentence)
            case .shown(let note):
                ScreenHeader(title: note.line, back: back)
                MarkdownView(parts: ItemMarkdown.parse(Self.body(of: note)), style: .chat)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                learnedFacts(note)
                if let show, note.learned != nil, note.sideChatId == nil {
                    WideButton(title: String(localized: "Show in the conversation", bundle: .module), isMain: false) { show(note) }
                }
            }
        }
    }

    /// The note without its first line when that is the line already on top as the title.
    static func body(of note: MemoryNote) -> String {
        var lines = note.text.components(separatedBy: "\n")
        while let first = lines.first, first.trimmingCharacters(in: .whitespaces).isEmpty { lines.removeFirst() }
        if let first = lines.first, first.trimmingCharacters(in: CharacterSet(charactersIn: "#->*+ \t")) == note.line {
            lines.removeFirst()
        }
        return lines.joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
    }

    @ViewBuilder private func learnedFacts(_ note: MemoryNote) -> some View {
        let facts = Self.facts(note, timeZone: timeZone)
        if !facts.isEmpty {
            RowCard(items: facts) { fact in ValueRow(title: fact.title, value: fact.value) }
        }
    }

    struct Fact: Identifiable {
        var id: String { title }
        var title: String
        var value: String
    }

    /// Where it was learned and on which day (a time does not fit on the row); nothing for a note from before that was
    /// kept.
    static func facts(_ note: MemoryNote, timeZone: TimeZone = .current) -> [Fact] {
        guard let learned = note.learned else { return [] }
        let place = note.sideChatId == nil
            ? String(localized: "In the conversation", bundle: .module) : String(localized: "In a side chat", bundle: .module)
        var facts = [Fact(title: String(localized: "Learned", bundle: .module), value: place)]
        if let at = learned.at {
            facts.append(Fact(title: String(localized: "When", bundle: .module),
                              value: at.formatted(Date.FormatStyle(date: .abbreviated, time: .omitted, timeZone: timeZone))))
        }
        return facts
    }
}

struct NoteScreen: View {
    var model: MemoryModel
    var name: String
    var back: () -> Void
    var show: ((MemoryNote) -> Void)?
    @State private var asking = false
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        ScrollView {
            NoteContent(model: model, name: name, back: back, show: show)
                .padding(ConnectionMetrics.inset)
        }
        .safeAreaInset(edge: .bottom) {
            if case .shown = model.notes[name] {
                NoteButtons(model: model) { asking = true }
                    .padding(ConnectionMetrics.inset)
                    .background(Neutral.background(scheme).color)
            }
        }
        .task { await model.open(name) }
        .screenFrame(scheme)
        .confirmationDialog(String(localized: "Forget this note?", bundle: .module), isPresented: $asking,
                            titleVisibility: .visible) {
            Button(String(localized: "Forget", bundle: .module), role: .destructive) {
                Task { if await model.forget(name) { back() } }
            }
        } message: {
            Text("It is deleted from your memory at home. This cannot be undone.", bundle: .module)
        }
    }
}

/// "Forget this", with what went wrong above it.
struct NoteButtons: View {
    var model: MemoryModel
    var forget: () -> Void

    var body: some View {
        VStack(spacing: 10) {
            if let problem = model.forgetProblem { WarningBox(text: problem) }
            WideButton(title: String(localized: "Forget this", bundle: .module), isMain: false,
                       isBusy: model.forgetting != nil, action: forget)
        }
    }
}
