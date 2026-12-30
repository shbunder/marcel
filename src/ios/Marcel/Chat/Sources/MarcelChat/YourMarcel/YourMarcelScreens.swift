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
                        nameHint: String(localized: "You can change it later: tap your Marcel.", bundle: .module))
        }
    }

    private var line: String {
        switch create.part {
        case .avatar: String(localized: "Tap the one that feels right.", bundle: .module)
        case .name: String(localized: "Most people keep Marcel. Any name works.", bundle: .module)
        case .tone: String(localized: "You can change this any time.", bundle: .module)
        }
    }
}

struct CreateStepButtons: View {
    var create: CreateMarcel

    var body: some View {
        let later: () -> Void = { create.later() }
        PartButtons(model: create.model, title: title, canSave: create.model.canSave(create.part),
                    later: create.canDoItLater ? later : nil) {
            Task { await create.next() }
        }
    }

    private var title: String {
        switch create.part {
        case .avatar, .name: String(localized: "Continue", bundle: .module)
        case .tone: String(localized: "Start talking", bundle: .module)
        }
    }
}

// MARK: Your Marcel

/// One row of "Your Marcel": a title, and on the same line what it is now. A row whose page does not exist yet is not
/// there: Family comes with MAR-286 (ADR-030).
struct YourMarcelRow: Identifiable, Equatable {
    enum ID: Hashable { case lookAndName, behaviour, memory, connections, thisPhone }

    var id: ID
    var title: String
    var value: String
    /// The value says Marcel needs the member: in orange, the one thing orange means.
    var needsYou = false

    /// `needsYou` is how many connections need signing in again; nil when this member has no connections to show.
    /// `memory`: whether the Memory row is there (MAR-240).
    static func rows(_ assistant: Assistant, needsYou: Int?, memory: Bool = false) -> [YourMarcelRow] {
        let animal = assistant.look.isStandIn ? "" : assistant.look.shortName
        var rows = [
            YourMarcelRow(id: .lookAndName, title: String(localized: "Look and name", bundle: .module),
                          value: animal.prefix(1).uppercased() + animal.dropFirst()),
            YourMarcelRow(id: .behaviour, title: String(localized: "Behaviour", bundle: .module), value: assistant.knownTone.title),
        ]
        if memory {
            rows.append(YourMarcelRow(id: .memory, title: String(localized: "Memory", bundle: .module), value: ""))
        }
        if let needsYou {
            rows.append(YourMarcelRow(id: .connections, title: String(localized: "Connections", bundle: .module), value: needsYouWords(needsYou),
                                      needsYou: needsYou > 0))
        }
        rows.append(YourMarcelRow(id: .thisPhone, title: String(localized: "This phone", bundle: .module), value: ""))
        return rows
    }

    private static func needsYouWords(_ count: Int) -> String {
        switch count {
        case ...0: ""
        case 1: String(localized: "1 needs you", bundle: .module)
        default: String(localized: "\(count) need you", bundle: .module)
        }
    }
}

/// Where "Your Marcel" leads. The connection screens are pages of the same stack, so Back from Connections comes back
/// here (MAR-217).
enum YourMarcelPlace: Hashable {
    case page(YourMarcelModel.Page)
    case connections
    case connection(ConnectionRoute)
    case thisPhone
    case widget
    /// The Memory page, and one note of it, by its name (MAR-240).
    case memory
    case note(String)
}

/// "Your Marcel" (PROFILE-1, ADR-030): a full page behind the avatar, with the animal and its name, then one card of
/// rows of one line. It is the only place where the name, the look and the tone change.
public struct YourMarcelScreen: View {
    @Bindable var model: YourMarcelModel
    var connections: ConnectionsModel?
    /// The member's notes, for the Memory row. Nil: no row.
    var memory: MemoryModel?
    var phone: PairedBackend?
    var settings: PhoneSettings
    var disconnect: () -> Void
    /// Back to the conversation.
    var close: () -> Void
    /// "Show in the conversation" on a note: the conversation shows the reply that wrote it, once this page is closed.
    var showNote: (MemoryNote) -> Void = { _ in }

    @State private var path: [YourMarcelPlace]
    @Environment(\.colorScheme) private var scheme

    public init(model: YourMarcelModel, connections: ConnectionsModel?, memory: MemoryModel? = nil,
                phone: PairedBackend?, settings: PhoneSettings, disconnect: @escaping () -> Void,
                close: @escaping () -> Void) {
        self.init(model: model, connections: connections, memory: memory, phone: phone, settings: settings, path: [],
                  disconnect: disconnect, close: close)
    }

    /// Starts further in than the page: at a note its "remembered" mark opened, and for the tests.
    init(model: YourMarcelModel, connections: ConnectionsModel?, memory: MemoryModel? = nil, phone: PairedBackend?,
         settings: PhoneSettings, path: [YourMarcelPlace], disconnect: @escaping () -> Void,
         close: @escaping () -> Void, showNote: @escaping (MemoryNote) -> Void = { _ in }) {
        self.model = model
        self.connections = connections
        self.memory = memory
        self.showNote = showNote
        self.phone = phone
        self.settings = settings
        self.disconnect = disconnect
        self.close = close
        _path = State(initialValue: path)
    }

    public var body: some View {
        NavigationStack(path: $path) {
            ScrollView {
                YourMarcelContent(assistant: model.assistant, needsYou: connections.map(\.needsYou), memory: memory != nil,
                                  back: close) { row in
                    path.append(Self.place(of: row))
                }
                .padding(ConnectionMetrics.inset)
            }
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
            .task { await connections?.load() }
            .navigationDestination(for: YourMarcelPlace.self, destination: destination)
        }
        .memberAvatar(model.assistant.look)
        .onDisappear { model.startOver() }
    }

    static func place(of row: YourMarcelRow.ID) -> YourMarcelPlace {
        switch row {
        case .lookAndName: .page(.lookAndName)
        case .behaviour: .page(.behaviour)
        case .memory: .memory
        case .connections: .connections
        case .thisPhone: .thisPhone
        }
    }

    @ViewBuilder private func destination(_ place: YourMarcelPlace) -> some View {
        let back = { if !path.isEmpty { path.removeLast() } }
        switch place {
        case .page(let page):
            ChoicePageScreen(page: page, model: model, back: back)
                // What was chosen and left unsaved last time is gone when a page opens.
                .onAppear { model.startOver() }
        case .connections:
            if let connections {
                ScrollView {
                    ConnectionsListContent(model: connections, back: back) { path.append(.connection($0)) }
                        .padding(ConnectionMetrics.inset)
                }
                .refreshable { await connections.load() }
                .task { await connections.load() }
                .screenFrame(scheme)
            }
        case .connection(let route):
            if let connections {
                ConnectionDestination(model: connections, route: route, open: { path.append(.connection($0)) },
                                      back: back, close: close)
            }
        case .thisPhone:
            ThisPhoneScreen(settings: settings, phone: phone, back: back, widget: { path.append(.widget) }) {
                close()
                disconnect()
            }
        case .widget:
            WidgetHowToScreen(assistant: model.assistant, back: back)
        case .memory:
            if let memory { MemoryScreen(model: memory, back: back) { path.append(.note($0)) } }
        case .note(let name):
            if let memory {
                NoteScreen(model: memory, name: name, back: back) { note in
                    close()
                    showNote(note)
                }
            }
        }
    }
}

/// What "Your Marcel" draws, without the scroll view around it (the snapshot tests draw this).
struct YourMarcelContent: View {
    var assistant: Assistant
    var needsYou: Int?
    /// Whether the Memory row is there (MAR-240).
    var memory = false
    var back: () -> Void
    var open: (YourMarcelRow.ID) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            BackButton(action: back)
            VStack(spacing: 12) {
                AvatarStillView(look: assistant.look, box: ConnectionMetrics.avatar)
                    .accessibilityHidden(true)
                Text(assistant.name)
                    .font(.largeTitle.weight(.bold))
                    .foregroundStyle(Neutral.text(scheme).color)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
            }
            .frame(maxWidth: .infinity)
            RowCard(items: YourMarcelRow.rows(assistant, needsYou: needsYou, memory: memory)) { row in
                ValueRow(title: row.title, value: row.value, needsYou: row.needsYou) { open(row.id) }
            }
        }
    }
}

/// A row of one line: the title, what it is now in grey (or in orange when Marcel needs the member), and a chevron when
/// it opens something. With large text the value goes under the title.
struct ValueRow: View {
    var title: String
    var value: String
    var needsYou = false
    /// Nil: the row only shows, and its value can be selected.
    var action: (() -> Void)?
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        if let action {
            Button(action: action) { content(chevron: true) }
                .buttonStyle(.plain)
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isButton)
        } else {
            content(chevron: false).accessibilityElement(children: .combine)
        }
    }

    private var titleText: some View { Text(title).foregroundStyle(Neutral.text(scheme).color) }

    @ViewBuilder private var valueText: some View {
        if !value.isEmpty {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                if needsYou {
                    // On the first line's baseline, also when large text wraps the words.
                    Rectangle().fill(ConnectionColors.needsYou.color).frame(width: 8, height: 8)
                        .alignmentGuide(.firstTextBaseline) { $0[.bottom] }
                        .accessibilityHidden(true)
                }
                Text(value)
                    .foregroundStyle((needsYou ? ConnectionColors.warningText(scheme) : Neutral.quiet(scheme)).color)
                    .textSelection(.enabled)
            }
        }
    }

    private func content(chevron: Bool) -> some View {
        HStack(spacing: 12) {
            if textSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 4) {
                    titleText
                    valueText
                }
                .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            } else {
                titleText
                Spacer(minLength: 0)
                valueText.multilineTextAlignment(.trailing)
            }
            if chevron {
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .frame(minHeight: PixelMetrics.minTapTarget + 8)
        .contentShape(Rectangle())
    }
}

/// Look and name, or Behaviour: what is chosen, and Save. "Back" leaves it as it was.
struct ChoicePageScreen: View {
    var page: YourMarcelModel.Page
    var model: YourMarcelModel
    var back: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                ChoicePageContent(page: page, model: model, back: back)
                    .padding(ConnectionMetrics.inset)
            }
            .scrollDismissesKeyboard(.interactively)
            .safeAreaInset(edge: .bottom) {
                PartButtons(model: model, title: String(localized: "Save", bundle: .module), canSave: model.canSave(page)) {
                    Task { if await model.save(page) { back() } }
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

/// What a choice page draws above its buttons (the snapshot tests draw this). Look and name: the name on top, then the
/// same chooser as at first start. Behaviour: today the tone.
struct ChoicePageContent: View {
    var page: YourMarcelModel.Page
    @Bindable var model: YourMarcelModel
    var back: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            // "Back" waits for a save: the page closes by itself when it is done.
            ScreenHeader(title: page.title, back: back).disabled(model.saving)
            Group {
                switch page {
                case .lookAndName:
                    NameChoice(model: model, showsAvatar: false)
                    AvatarChoice(model: model)
                case .behaviour:
                    ToneChoice(tone: $model.tone)
                }
            }
            .disabled(model.saving)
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
            case .name: NameChoice(model: model, hint: nameHint, showsAvatar: true)
            case .tone: ToneChoice(tone: $model.tone)
            }
        }
        .disabled(model.saving)
    }
}

/// The buttons under a choice, with what went wrong above them.
struct PartButtons: View {
    var model: YourMarcelModel
    var title: String
    var canSave: Bool
    var later: (() -> Void)?
    var save: () -> Void
    @Environment(\.reportNameLayout) private var report

    var body: some View {
        VStack(spacing: 10) {
            if let problem = model.problem { WarningBox(text: problem) }
            WideButton(title: title, isMain: true, isEnabled: canSave, isBusy: model.saving,
                       action: save)
            if let later { WideButton(title: String(localized: "Do this later", bundle: .module), isMain: false, action: later) }
        }
        .onGeometryChange(for: CGRect.self) { $0.frame(in: .global) } action: { report?("buttons", $0) }
    }
}

/// The fifteen in three named rows, still. A tap chooses one; the chosen one has a ring in the button colour (FIRST-2).
struct AvatarChoice: View {
    var model: YourMarcelModel

    /// About 56 points each, as drawn. They do not grow with the text: a row that does not fit wraps.
    static let box: CGFloat = 56

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            ForEach(YourMarcelModel.avatarRows, id: \.name) { row in
                VStack(alignment: .leading, spacing: 8) {
                    GroupLabel(text: row.name)
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: Self.box + 4), spacing: 6, alignment: .leading)],
                              alignment: .leading, spacing: 10) {
                        ForEach(row.looks, id: \.self) { look in
                            AvatarCell(look: look, isOn: look == model.avatar) { model.choose(look) }
                        }
                    }
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// One of the fifteen: a button read by its words, "Selected" when it is the chosen one.
struct AvatarCell: View {
    var look: AvatarLook
    var isOn: Bool
    var choose: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.memberLook) private var member

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: 16, style: .continuous)
        Button(action: choose) {
            AvatarStillView(look: look, box: AvatarChoice.box)
                .background(ConnectionColors.surface(scheme).color, in: shape)
                .padding(2)
                .overlay { if isOn { shape.strokeBorder(member.button.color, lineWidth: 3) } }
                .contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityRepresentation { Button(look.inWords, action: choose) }
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }
}

struct NameChoice: View {
    /// The line under the name field, which the screens scroll to when a name is too long (MAR-106).
    static let reasonID = "name-reason"

    @Bindable var model: YourMarcelModel
    var hint: String?
    /// The chosen animal above the field. Not on Look and name, where the chooser under it shows it.
    var showsAvatar = true
    @Environment(\.colorScheme) private var scheme
    @Environment(\.fieldsDrawnStill) private var still
    @Environment(\.reportNameLayout) private var report
    @Environment(\.revealNameReason) private var reveal
    @FocusState private var typing: Bool

    var body: some View {
        VStack(spacing: 16) {
            if showsAvatar {
                AvatarStillView(look: model.avatar, box: ConnectionMetrics.avatar)
                    .accessibilityHidden(true)
            }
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
