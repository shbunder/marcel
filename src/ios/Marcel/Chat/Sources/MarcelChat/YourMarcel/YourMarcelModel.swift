import AvatarKit
import MarcelCore
import Observation

/// How the assistant speaks. The backend knows the same three.
public enum Tone: String, CaseIterable, Identifiable, Sendable {
    case plain, warm, playful

    public var id: Self { self }
    var title: String {
        switch self {
        case .plain: String(localized: "Plain", bundle: .module)
        case .warm: String(localized: "Warm", bundle: .module)
        case .playful: String(localized: "Playful", bundle: .module)
        }
    }

    var about: String {
        switch self {
        case .plain: String(localized: "Short and to the point.", bundle: .module)
        case .warm: String(localized: "Friendly, with a few more words.", bundle: .module)
        case .playful: String(localized: "Light, with a wink.", bundle: .module)
        }
    }

    /// The same answer in each tone.
    var example: String {
        switch self {
        case .plain: String(localized: "Rain from three. Take an umbrella.", bundle: .module)
        case .warm: String(localized: "It will rain from three, so maybe take an umbrella for the way home.", bundle: .module)
        case .playful: String(localized: "Rain from three. Your umbrella has been waiting for this.", bundle: .module)
        }
    }

    /// What VoiceOver reads for the tone's card.
    var spoken: String { String(localized: "\(title). \(about) For example: \(example)", bundle: .module) }
}

/// What a member makes their own: their assistant's avatar, name and tone (AVATAR-3). Behind "Create your Marcel" and
/// behind Settings. What is chosen here counts only once it is saved on the backend.
@MainActor
@Observable
public final class YourMarcelModel {
    public enum Part: CaseIterable, Sendable {
        case avatar, name, tone

        @MainActor func title(_ model: YourMarcelModel) -> String {
            switch self {
            case .avatar: String(localized: "Who is your Marcel?", bundle: .module)
            case .name: String(localized: "What do you call it?", bundle: .module)
            case .tone: String(localized: "How should \(model.trimmedName) talk?", bundle: .module)
            }
        }
    }

    /// As saved on the backend.
    public private(set) var assistant: Assistant

    /// What is chosen on screen; the stand-in while none of the fifteen is.
    public private(set) var avatar: AvatarLook
    public var name: String
    public var tone: Tone

    /// While this is true nothing on screen changes: what is being saved is what shows.
    public private(set) var saving = false
    /// Why the last save did not go through; nil when it did.
    public private(set) var problem: String?
    /// The backend no longer knows this phone. The app goes back to the welcome screen.
    public private(set) var signedOut = false

    @ObservationIgnored private let client: any AssistantClient
    @ObservationIgnored private let saved: (Assistant) -> Void

    /// The backend allows no longer name.
    static let longestName = 30

    /// `saved` is told the assistant as it now is, each time a change went through.
    public init(assistant: Assistant, client: any AssistantClient, saved: @escaping (Assistant) -> Void) {
        self.assistant = assistant
        self.client = client
        self.saved = saved
        avatar = Self.startingAvatar(for: assistant)
        name = assistant.name
        tone = assistant.knownTone
    }

    /// Forgets what was chosen but not saved.
    public func startOver() {
        (avatar, name, tone) = (Self.startingAvatar(for: assistant), assistant.name, assistant.knownTone)
        problem = nil
    }

    /// The assistant as the backend now says it is, perhaps changed on another phone. What the member is in the middle
    /// of choosing stays.
    public func heard(_ new: Assistant) {
        let old = assistant
        assistant = new
        if name == old.name { name = new.name }
        if tone == old.knownTone { tone = new.knownTone }
        if avatar == old.look { avatar = new.look }
    }

    // MARK: The avatar

    /// The fifteen in their three rows, each with its name (FIRST-2).
    static var avatarRows: [(name: String, looks: [AvatarLook])] {
        let names = [
            String(localized: "Savanna", bundle: .module), String(localized: "Water", bundle: .module),
            String(localized: "Night and stories", bundle: .module),
        ]
        return zip(names, AvatarLook.readyMade).map { (name: $0, looks: $1) }
    }

    /// Chooses one of the fifteen. The screen takes its colours at once.
    public func choose(_ look: AvatarLook) {
        guard !saving, !look.isStandIn else { return }
        avatar = look
    }

    /// Whether one of the fifteen is chosen. A member without one, or with a code this version does not know, starts
    /// with none: the stand-in is never offered to save.
    public var hasChosenAvatar: Bool { !avatar.isStandIn }

    /// The avatar a member starts on: their own, or the stand-in when they have none this version knows.
    static func startingAvatar(for assistant: Assistant) -> AvatarLook { assistant.look }

    // MARK: Saving

    var trimmedName: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }

    public var canSaveName: Bool { !trimmedName.isEmpty && nameLine == nil }

    /// Whether this part can be saved as it is chosen now.
    func canSave(_ part: Part) -> Bool {
        switch part {
        case .avatar: hasChosenAvatar
        case .name: canSaveName
        case .tone: true
        }
    }

    /// Why this name cannot be saved, when it is too long. Counted as the backend counts.
    var nameLine: String? {
        trimmedName.unicodeScalars.count > Self.longestName ? String(localized: "At most \(Self.longestName) letters.", bundle: .module) : nil
    }

    /// Saves one part. True when the backend has it, also when it had it already.
    public func save(_ part: Part) async -> Bool {
        guard !saving, canSave(part) else { return false }
        problem = nil
        guard let change = change(part) else { return true }
        saving = true
        defer { saving = false }
        do {
            let now = try await client.change(change)
            assistant = now
            if part == .name { name = now.name }
            saved(now)
            return true
        } catch AssistantError.signedOut {
            signedOut = true
        } catch {
            problem = (error as? AssistantError ?? .unexpected(0)).sentence
        }
        return false
    }

    /// Asks the backend for the assistant's introduction, the first message of the conversation (MAR-6). It is a
    /// welcome, not a step: when it does not come, the member goes on to their conversation all the same.
    public func introduce() async {
        do {
            try await client.introduce()
        } catch AssistantError.signedOut {
            signedOut = true
        } catch {}
    }

    /// What to ask of the backend for this part; nil when it has it already.
    private func change(_ part: Part) -> AssistantChange? {
        switch part {
        case .avatar: avatar.code == assistant.avatar ? nil : AssistantChange(avatar: avatar.code)
        case .name: trimmedName == assistant.name ? nil : AssistantChange(name: trimmedName)
        case .tone: tone.rawValue == assistant.tone ? nil : AssistantChange(tone: tone.rawValue)
        }
    }
}

extension Assistant {
    /// The avatar to draw: the stand-in until one is picked, and for a code this version does not know.
    public var look: AvatarLook { AvatarLook.forCode(avatar) }

    var knownTone: Tone { Tone(rawValue: tone) ?? .plain }
}

/// "Create your Marcel", straight after pairing: the avatar, then the name, then the tone. Each step is saved as it is
/// left, so an app closed halfway loses nothing; the rest can be done in Settings.
@MainActor
@Observable
public final class CreateMarcel {
    public let model: YourMarcelModel
    public private(set) var part = YourMarcelModel.Part.avatar
    public private(set) var done = false

    public init(model: YourMarcelModel) { self.model = model }

    /// Asked once: of a phone just paired by a member who never picked an avatar. Not when the backend says nothing of
    /// the assistant: it is too old to save one.
    public static func isFor(_ assistant: Assistant?) -> Bool { assistant.map { $0.avatar == nil } ?? false }

    private static let parts = YourMarcelModel.Part.allCases
    private var at: Int { Self.parts.firstIndex(of: part)! }

    var stepLabel: String { String(localized: "Step \(at + 1) of \(Self.parts.count)", bundle: .module) }
    var canGoBack: Bool { at > 0 }
    /// Offered only when saving did not work, so nothing keeps the member from their conversation.
    var canDoItLater: Bool { model.problem != nil }

    func next() async {
        guard await model.save(part) else { return }
        guard at + 1 == Self.parts.count else {
            part = Self.parts[at + 1]
            return
        }
        // Before the conversation opens, so it opens on the introduction.
        await model.introduce()
        done = true
    }

    func back() { if canGoBack, !model.saving { part = Self.parts[at - 1] } }

    func later() { done = true }
}

/// One row of "Your Marcel" in Settings.
struct SettingsRow: Identifiable, Equatable {
    var part: YourMarcelModel.Part
    var title: String
    var value: String
    var id: YourMarcelModel.Part { part }

    static func rows(_ assistant: Assistant) -> [SettingsRow] {
        let avatar = assistant.look.shortName
        return [
            SettingsRow(part: .avatar, title: String(localized: "Look", bundle: .module),
                        value: avatar.prefix(1).uppercased() + avatar.dropFirst()),
            SettingsRow(part: .name, title: String(localized: "Name", bundle: .module), value: assistant.name),
            SettingsRow(part: .tone, title: String(localized: "Tone", bundle: .module), value: assistant.knownTone.title),
        ]
    }
}
