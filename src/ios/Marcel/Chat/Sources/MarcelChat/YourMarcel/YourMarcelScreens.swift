import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI

// MARK: Creating

/// "Create your Marcel", straight after pairing: three steps, one question each.
public struct CreateMarcelScreen: View {
    @Bindable var create: CreateMarcel
    /// All three answered, or put off: on to the conversation.
    var finished: () -> Void

    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    public init(create: CreateMarcel, finished: @escaping () -> Void) {
        self.create = create
        self.finished = finished
    }

    public var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                CreateStepContent(create: create)
                    .padding(ConnectionMetrics.inset)
            }
            // A new scroll view for each step, so the next one opens at its top (MAR-105), not where the last was scrolled.
            .id(create.part)
            .scrollDismissesKeyboard(.interactively)
            .safeAreaInset(edge: .bottom) {
                CreateStepButtons(create: create)
                    .padding(ConnectionMetrics.inset)
                    .background(Neutral.background(scheme).color)
            }
            // A name too long for the backend: its reason is brought up above the buttons, with the field above it (MAR-106).
            .onChange(of: create.model.nameLine, initial: true) { _, line in
                if line != nil { proxy.scrollTo(NameChoice.reasonID, anchor: .bottom) }
            }
            // A bigger text size can push the field under the buttons again (MAR-106).
            .onChange(of: textSize) { _, _ in
                if create.model.nameLine != nil { proxy.scrollTo(NameChoice.reasonID, anchor: .bottom) }
            }
            // Typing into the name field brings the reason up too: the keyboard comes up with it.
            .environment(\.revealNameReason) { proxy.scrollTo(NameChoice.reasonID, anchor: .bottom) }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            // The screen already has the colours of the avatar on it.
            .memberAvatar(create.model.avatar)
            .onChange(of: create.done) { _, done in if done { finished() } }
        }
    }
}

struct CreateStepContent: View {
    @Bindable var create: CreateMarcel

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            VStack(alignment: .leading, spacing: 8) {
                if create.canGoBack { BackButton { create.back() }.disabled(create.model.saving) }
                GroupLabel(text: create.stepLabel)
                ScreenHeader(title: create.part.title(create.model), subtitle: line, back: nil)
            }
            PartContent(part: create.part, model: create.model,
                        nameHint: String(localized: "You can change the name later in Settings.", bundle: .module))
        }
    }

    private var line: String {
        switch create.part {
        case .avatar: String(localized: "Shuffle until one feels right.", bundle: .module)
        case .name: String(localized: "Most people keep Marcel. Any name works.", bundle: .module)
        case .tone: String(localized: "You can change this any time.", bundle: .module)
        }
    }
}

struct CreateStepButtons: View {
    var create: CreateMarcel

    var body: some View {
        let later: () -> Void = { create.later() }
        PartButtons(part: create.part, model: create.model, title: title, later: create.canDoItLater ? later : nil) {
            Task { await create.next() }
        }
    }

    private var title: String {
        switch create.part {
        case .avatar: String(localized: "This is my Marcel", bundle: .module)
        case .name: String(localized: "Continue", bundle: .module)
        case .tone: String(localized: "Start talking", bundle: .module)
        }
    }
}

// MARK: Settings

/// Settings, a full screen opened from the sheet behind the avatar: your Marcel's avatar, name and tone, each behind a
/// row.
public struct SettingsScreen: View {
    @Bindable var model: YourMarcelModel
    /// Back to the conversation.
    var close: () -> Void

    @State private var path: [YourMarcelModel.Part] = []
    @Environment(\.colorScheme) private var scheme

    public init(model: YourMarcelModel, close: @escaping () -> Void) {
        self.model = model
        self.close = close
    }

    public var body: some View {
        NavigationStack(path: $path) {
            ScrollView {
                SettingsContent(assistant: model.assistant, back: close) { part in
                    model.startOver()
                    path.append(part)
                }
                .padding(ConnectionMetrics.inset)
            }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: YourMarcelModel.Part.self) { part in
                SettingsPartScreen(part: part, model: model) { path = [] }
            }
        }
        .memberAvatar(model.assistant.look)
        .onDisappear { model.startOver() }
    }
}

struct SettingsContent: View {
    var assistant: Assistant
    var back: () -> Void
    var open: (YourMarcelModel.Part) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: String(localized: "Settings", bundle: .module), back: back)
            VStack(alignment: .leading, spacing: 8) {
                GroupLabel(text: String(localized: "Your Marcel", bundle: .module))
                RowCard(items: SettingsRow.rows(assistant)) { row in
                    SettingsRowView(row: row, avatar: assistant.look) { open(row.part) }
                }
            }
        }
    }
}

struct SettingsRowView: View {
    var row: SettingsRow
    var avatar: AvatarLook
    var open: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    private var title: some View { Text(row.title).foregroundStyle(Neutral.text(scheme).color) }
    private var value: some View { Text(row.value).foregroundStyle(Neutral.quiet(scheme).color) }
    @ViewBuilder private var picture: some View {
        if row.part == .avatar { AvatarStillView(look: avatar, box: 42) }
    }

    var body: some View {
        Button(action: open) {
            HStack(spacing: 12) {
                if textSize.isAccessibilitySize {
                    // Large text: the value goes under the title.
                    VStack(alignment: .leading, spacing: 4) {
                        title
                        value
                    }
                    Spacer(minLength: 0)
                    picture
                } else {
                    title
                    Spacer(minLength: 0)
                    picture
                    value.multilineTextAlignment(.trailing)
                }
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 8)
            .frame(minHeight: PixelMetrics.minTapTarget + 8)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
    }
}

/// One of the three, changed from Settings. "Back" leaves it as it was.
struct SettingsPartScreen: View {
    var part: YourMarcelModel.Part
    var model: YourMarcelModel
    var back: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    // "Back" waits for a save: the page closes by itself when it is done.
                    ScreenHeader(title: part.title(model), back: back).disabled(model.saving)
                    PartContent(part: part, model: model)
                }
                .padding(ConnectionMetrics.inset)
            }
            .scrollDismissesKeyboard(.interactively)
            .safeAreaInset(edge: .bottom) {
                PartButtons(part: part, model: model, title: part == .avatar ? String(localized: "This is my Marcel", bundle: .module) : String(localized: "Save", bundle: .module)) {
                    Task { if await model.save(part) { back() } }
                }
                .padding(ConnectionMetrics.inset)
                .background(Neutral.background(scheme).color)
            }
            // A name too long for the backend: its reason is brought up above the buttons, with the field above it (MAR-106).
            .onChange(of: model.nameLine, initial: true) { _, line in
                if line != nil { proxy.scrollTo(NameChoice.reasonID, anchor: .bottom) }
            }
            // A bigger text size can push the field under the buttons again (MAR-106).
            .onChange(of: textSize) { _, _ in
                if model.nameLine != nil { proxy.scrollTo(NameChoice.reasonID, anchor: .bottom) }
            }
            // Typing into the name field brings the reason up too: the keyboard comes up with it.
            .environment(\.revealNameReason) { proxy.scrollTo(NameChoice.reasonID, anchor: .bottom) }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
            .memberAvatar(model.avatar)
        }
    }
}

// MARK: The three choices

struct PartContent: View {
    var part: YourMarcelModel.Part
    @Bindable var model: YourMarcelModel
    /// The line under the name field.
    var nameHint: String?

    var body: some View {
        Group {
            switch part {
            case .avatar: AvatarChoice(model: model)
            case .name: NameChoice(model: model, hint: nameHint)
            case .tone: ToneChoice(tone: $model.tone)
            }
        }
        .disabled(model.saving)
    }
}

/// The buttons under a choice, with what went wrong above them.
struct PartButtons: View {
    var part: YourMarcelModel.Part
    var model: YourMarcelModel
    var title: String
    var later: (() -> Void)?
    var save: () -> Void
    @Environment(\.reportNameLayout) private var report

    var body: some View {
        VStack(spacing: 10) {
            if let problem = model.problem { WarningBox(text: problem) }
            if part == .avatar { WideButton(title: String(localized: "Shuffle", bundle: .module), isMain: false, isEnabled: !model.saving) { model.shuffle() } }
            WideButton(title: title, isMain: true, isEnabled: part != .name || model.canSaveName, isBusy: model.saving,
                       action: save)
            if let later { WideButton(title: String(localized: "Do this later", bundle: .module), isMain: false, action: later) }
        }
        .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { report?("buttons", $0) }
    }
}

/// The avatar chosen now, alive; what to keep in the next shuffle; and three others to take instead.
struct AvatarChoice: View {
    var model: YourMarcelModel
    @State private var taps = 0
    @Environment(\.colorScheme) private var scheme
    @Environment(\.fieldsDrawnStill) private var still

    var body: some View {
        VStack(spacing: 12) {
            Group {
                if still {
                    AvatarStillView(look: model.avatar, box: 168)
                } else {
                    LivingAvatarView(look: model.avatar, state: .idle, box: 168, dozes: false, taps: taps)
                        .onTapGesture { taps += 1 }
                }
            }
            .accessibilityHidden(true)
            Text(model.avatar.inWords)
                .font(.subheadline)
                .foregroundStyle(Neutral.quiet(scheme).color)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 8) { keeps }.fixedSize()
                VStack(spacing: 8) { keeps }
            }
            VStack(spacing: 8) {
                GroupLabel(text: String(localized: "Or one of these", bundle: .module))
                HStack(spacing: 10) {
                    ForEach(model.others, id: \.self) { other in
                        Button { model.take(other) } label: {
                            AvatarStillView(look: other, box: 84)
                                .background(ConnectionColors.surface(scheme).color,
                                            in: RoundedRectangle(cornerRadius: 20, style: .continuous))
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(String(localized: "Take \(other.shortNameWithThe)", bundle: .module))
                    }
                }
            }
            .padding(.top, 8)
        }
        .frame(maxWidth: .infinity)
    }

    @ViewBuilder private var keeps: some View {
        KeepButton(title: String(localized: "Keep this animal", bundle: .module), isOn: model.kept == .animal) { model.keep(.animal) }
        KeepButton(title: String(localized: "Keep these colours", bundle: .module), isOn: model.kept == .colours) { model.keep(.colours) }
    }
}

/// A switch in the form of a pill: dark with a tick when on.
struct KeepButton: View {
    var title: String
    var isOn: Bool
    var toggle: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Button(action: toggle) {
            HStack(spacing: 6) {
                if isOn { Image(systemName: "checkmark").font(.footnote.weight(.bold)) }
                Text(title).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
            }
            .font(.subheadline)
            .foregroundStyle((isOn ? Neutral.background(scheme) : Neutral.text(scheme)).color)
            .padding(.horizontal, 14)
            .padding(.vertical, 6)
            .frame(minHeight: PixelMetrics.minTapTarget)
            .background((isOn ? Neutral.text(scheme) : ConnectionColors.surface(scheme)).color, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

struct NameChoice: View {
    /// The line under the name field, which the screens scroll to when a name is too long (MAR-106).
    static let reasonID = "name-reason"

    @Bindable var model: YourMarcelModel
    var hint: String?
    @Environment(\.colorScheme) private var scheme
    @Environment(\.fieldsDrawnStill) private var still
    @Environment(\.reportNameLayout) private var report
    @Environment(\.revealNameReason) private var reveal
    @FocusState private var typing: Bool

    var body: some View {
        VStack(spacing: 16) {
            AvatarStillView(look: model.avatar, box: ConnectionMetrics.avatar)
                .accessibilityHidden(true)
            Group {
                if still {
                    Text(model.name)
                } else {
                    TextField(String(localized: "Name", bundle: .module), text: $model.name)
                        .textInputAutocapitalization(.words)
                        .autocorrectionDisabled()
                        .submitLabel(.done)
                        .focused($typing)
                }
            }
            .font(.title2.weight(.bold))
            .multilineTextAlignment(.center)
            .foregroundStyle(Neutral.text(scheme).color)
            .padding(.horizontal, 16)
            .frame(maxWidth: .infinity, minHeight: 60)
            .background(ConnectionColors.surface(scheme).color,
                        in: RoundedRectangle(cornerRadius: 18, style: .continuous))
            .accessibilityLabel(String(localized: "Name of your Marcel", bundle: .module))
            .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { report?("field", $0) }
            if let line = model.nameLine ?? hint {
                Text(line)
                    .font(.footnote)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .multilineTextAlignment(.center)
                    .id(Self.reasonID)
                    .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { report?("reason", $0) }
            }
        }
        .frame(maxWidth: .infinity)
        .onChange(of: typing) { _, on in if on { reveal?() } }
    }
}

/// The three tones, each with the same answer said its way.
struct ToneChoice: View {
    @Binding var tone: Tone
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(spacing: 10) {
            ForEach(Tone.allCases) { one in
                Button { tone = one } label: { card(one, isOn: one == tone) }
                    .buttonStyle(.plain)
                    // One button in words for VoiceOver. Without it, VoiceOver tools find the card's lines and its
                    // tick ("Selected", on every card) inside the button.
                    .accessibilityRepresentation { Button(one.spoken) { tone = one } }
                    .accessibilityAddTraits(one == tone ? .isSelected : [])
            }
        }
    }

    private func card(_ one: Tone, isOn: Bool) -> some View {
        let shape = RoundedRectangle(cornerRadius: 18, style: .continuous)
        return HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text(one.title).font(.body.weight(.semibold))
                Text(one.about).font(.footnote).foregroundStyle(Neutral.quiet(scheme).color)
                Text(one.example).font(.subheadline)
            }
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
            Image(systemName: "checkmark")
                // The circle does not grow with the text, so neither does the tick.
                .font(.system(size: 12, weight: .bold))
                .foregroundStyle(Neutral.background(scheme).color)
                .opacity(isOn ? 1 : 0)
                .frame(width: 24, height: 24)
                .background((isOn ? Neutral.text(scheme) : Neutral.background(scheme)).color, in: Circle())
                .accessibilityHidden(true)
        }
        .foregroundStyle(Neutral.text(scheme).color)
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
        .background(ConnectionColors.surface(scheme).color, in: shape)
        .overlay { if isOn { shape.strokeBorder(Neutral.text(scheme).color, lineWidth: 2) } }
        .contentShape(shape)
    }
}

extension EnvironmentValues {
    /// Tests only: told where a part of the name screen sits on the screen, in window points ("field", "reason",
    /// "buttons"). Nil in the app, so nothing is reported (MAR-106).
    @Entry var reportNameLayout: ((String, CGRect) -> Void)? = nil
}

extension EnvironmentValues {
    /// Brings the reason of a too-long name up above the buttons. The screen sets it; the name field calls it when it
    /// gets the keyboard (MAR-106).
    @Entry var revealNameReason: (() -> Void)? = nil
}
