import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
#if canImport(SafariServices)
import SafariServices
#endif

/// Connections as a full screen of its own, opened at a sign-in from a card in the conversation (MAR-8). From "Your
/// Marcel" the same screens are pages of that stack (PROFILE-1). Every screen is drawn from the `GET /connections` answer; none knows any one connection.
public struct ConnectionsScreen: View {
    @Bindable var model: ConnectionsModel
    /// Back to the conversation.
    var close: () -> Void

    @State private var path: [ConnectionRoute]
    @Environment(\.colorScheme) private var scheme

    public init(model: ConnectionsModel, close: @escaping () -> Void) {
        self.init(model: model, path: [], close: close)
    }

    /// Starts further in than the list, for the tests.
    init(model: ConnectionsModel, path: [ConnectionRoute], close: @escaping () -> Void) {
        self.model = model
        self.close = close
        _path = State(initialValue: path)
    }

    public var body: some View {
        NavigationStack(path: $path) {
            ScrollView {
                ConnectionsListContent(model: model, back: close) { path.append($0) }
                    .padding(ConnectionMetrics.inset)
            }
            .refreshable { await model.load() }
            .task { await model.load() }
            .screenFrame(scheme)
            .navigationDestination(for: ConnectionRoute.self) { route in
                ConnectionDestination(model: model, route: route, open: { path.append($0) },
                                      back: { path.removeLast() }, close: close)
            }
        }
    }
}

/// The screen a route leads to, in whichever stack it is: this one, or "Your Marcel" (PROFILE-1).
struct ConnectionDestination: View {
    var model: ConnectionsModel
    var route: ConnectionRoute
    var open: (ConnectionRoute) -> Void
    var back: () -> Void
    /// Back to the conversation.
    var close: () -> Void

    var body: some View {
        switch route {
        case .connection(let id):
            ConnectionDetailScreen(model: model, id: id, back: back, openForm: { open(.form(id)) },
                                   openList: { open(.list(id, $0)) }, addSite: { open(.addSite(id)) })
        case .form(let id):
            SignInFormScreen(model: model, id: id, back: back, close: close)
        case .list(let id, let list):
            EntryListScreen(model: model, id: id, list: list, back: back, open: { open(.entry(id, list, $0)) })
        case .entry(let id, let list, let entry):
            EntryEditorScreen(model: model, id: id, list: list, entry: entry, back: back)
        case .addSite:
            SiteSetUpScreen(model: model, back: back)
        }
    }
}

enum ConnectionRoute: Hashable {
    case connection(String)
    case form(String)
    /// A connection's list: the connection, then the list.
    case list(String, String)
    /// One entry of it, or a new one when the entry is nil.
    case entry(String, String, String?)
    /// Adding a site to the connection that keeps them (MAR-359).
    case addSite(String)
}

extension View {
    /// Plain background, no navigation bar: every connection screen draws its own back button.
    func screenFrame(_ scheme: ColorScheme) -> some View {
        self
            .background(Neutral.background(scheme).color.ignoresSafeArea())
            .toolbar(.hidden, for: .navigationBar)
    }
}

// MARK: The list

/// The list's content: title, grey line, then loading, out of reach, empty, or the groups.
struct ConnectionsListContent: View {
    var model: ConnectionsModel
    var back: () -> Void
    var open: (ConnectionRoute) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: model.title, subtitle: model.subtitle, back: back)
            switch model.phase {
            case .loading:
                ProgressView().controlSize(.small).frame(maxWidth: .infinity, alignment: .leading)
            case .failed(let sentence):
                WarningBox(text: sentence)
                WideButton(title: String(localized: "Try again", bundle: .module), isMain: true) { Task { await model.load() } }
            case .loaded where model.groups.isEmpty:
                Text(model.emptySentence)
                    .foregroundStyle(Neutral.quiet(scheme).color)
            case .loaded:
                ForEach(model.groups) { group in
                    VStack(alignment: .leading, spacing: 8) {
                        GroupLabel(text: group.label, needsYou: group.isNeedsYou)
                        RowCard(items: group.rows) { row in ConnectionRowView(row: row, open: open) }
                    }
                }
            }
        }
    }
}

struct ConnectionRowView: View {
    var row: ConnectionRow
    var open: (ConnectionRoute) -> Void
    @Environment(\.memberLook) private var look
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        PairRow {
            Button { open(.connection(row.id)) } label: {
                SignedRow(chevron: row.trailing == .chevron) {
                    ConnectionIcon(icon: row.connection.icon)
                } words: {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(row.name)
                            .font(.body.weight(.semibold))
                            .foregroundStyle(Neutral.text(scheme).color)
                        Text(row.secondLine)
                            .font(.subheadline)
                            .foregroundStyle(Neutral.quiet(scheme).color)
                    }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .combine)
        } second: {
            if row.trailing == .signIn {
                Button { open(.form(row.id)) } label: {
                    Text("Sign in", bundle: .module)
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(look.buttonText.color)
                        .padding(.horizontal, 14)
                        .frame(minHeight: 32)
                        .background(look.button.color, in: Capsule())
                }
                .buttonStyle(.plain)
                .frame(minHeight: PixelMetrics.minTapTarget)
                .accessibilityLabel(String(localized: "Sign in to \(row.name)", bundle: .module))
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .frame(minHeight: PixelMetrics.minTapTarget + 12)
        .opacity(row.isDimmed ? 0.6 : 1)
    }
}

// MARK: One connection

struct ConnectionDetailScreen: View {
    var model: ConnectionsModel
    var id: String
    var back: () -> Void
    var openForm: () -> Void
    var openList: (String) -> Void = { _ in }
    var addSite: () -> Void = {}

    @State private var asking = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let large = textSize.isAccessibilitySize
        Group {
            if let page = model.page(id) {
                // At the largest sizes the Back button and the buttons scroll with the text, so neither covers it.
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        if large { backRow }
                        ConnectionDetailContent(page: page, openList: openList).padding(ConnectionMetrics.inset)
                        if let sites = model.sitesShown(id) {
                            SitesSection(model: sites, add: addSite)
                                .padding(.horizontal, ConnectionMetrics.inset)
                                .padding(.bottom, ConnectionMetrics.inset)
                        }
                        // Large buttons would cover most of the page, so they come after the text instead.
                        if large { buttons(page) }
                    }
                }
                .safeAreaInset(edge: .top) {
                    if !large { backRow }
                }
                .safeAreaInset(edge: .bottom) {
                    if !large { buttons(page) }
                }
                .sheet(isPresented: $asking, onDismiss: model.clearSwitchOffProblem) {
                    if let sheet = model.switchOffSheet(id) {
                        SwitchOffSheetView(sheet: sheet, model: model, id: id) { asking = false }
                    }
                }
            } else {
                Spacer().safeAreaInset(edge: .top) { backRow }
            }
        }
        .screenFrame(scheme)
    }

    private var backRow: some View {
        HStack { BackButton(action: back); Spacer() }
            .padding(.horizontal, ConnectionMetrics.inset)
    }

    private func buttons(_ page: ConnectionPage) -> some View {
        ConnectionButtons(page: page) { action in
            switch action {
            case .openForm: openForm()
            case .switchOff: asking = true
            case .none: break
            }
        }
        .padding(ConnectionMetrics.inset)
    }
}

/// Everything of a connection's screen above its buttons.
struct ConnectionDetailContent: View {
    var page: ConnectionPage
    var openList: (String) -> Void = { _ in }
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: page.title, subtitle: page.subtitle, back: nil)
            switch page.body {
            case .lists(let lock):
                WhatItDoes(tools: page.tools)
                ListLines(lines: page.lists, open: openList)
                LockLine(text: lock)
            case .off(let signing, let lock, _):
                WhatItDoes(tools: page.tools)
                VStack(alignment: .leading, spacing: 8) {
                    GroupLabel(text: String(localized: "Signing in", bundle: .module))
                    RowCard(items: [Identified(signing)]) { item in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(item.value.title).foregroundStyle(Neutral.text(scheme).color)
                            Text(item.value.detail).font(.subheadline).foregroundStyle(Neutral.quiet(scheme).color)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 12)
                    }
                    LockLine(text: lock)
                }
            case .on(let given, let family):
                WhatItDoes(tools: page.tools)
                givenCard(String(localized: "Signed in with", bundle: .module), given)
                givenCard(String(localized: "Set up by you, for everyone", bundle: .module), family)
            case .stopped(let bold, let text, let note):
                WarningBox(bold: bold, text: text)
                Text(note).foregroundStyle(Neutral.text(scheme).color)
            case .waiting(let text, let lock):
                Text(text).foregroundStyle(Neutral.text(scheme).color)
                WhatItDoes(tools: page.tools)
                LockLine(text: lock)
            case .notInThisVersion(let sentence), .notAvailable(let sentence):
                WhatItDoes(tools: page.tools)
                Text(sentence).foregroundStyle(Neutral.quiet(scheme).color)
            }
            if !page.body.isLists { ListLines(lines: page.lists, open: openList) }
        }
    }

    @ViewBuilder private func givenCard(_ label: String, _ rows: [ConnectionPage.Given]) -> some View {
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
                GroupLabel(text: label)
                RowCard(items: rows.map(Identified.init)) { item in
                    PairRow {
                        Text(item.value.label).foregroundStyle(Neutral.text(scheme).color)
                    } second: {
                        Text(item.value.value).font(.subheadline).foregroundStyle(Neutral.quiet(scheme).color)
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
                    .accessibilityElement(children: .combine)
                }
            }
        }
    }
}

/// A value with an id for `ForEach`, by its position.
private struct Identified<Value>: Identifiable {
    var value: Value
    var id: String { "\(value)" }
    init(_ value: Value) { self.value = value }
}

/// The buttons at the bottom. A connection that is on has its two side by side, unless the text is large.
struct ConnectionButtons: View {
    var page: ConnectionPage
    var tap: (ConnectionPage.Button.Action) -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        VStack(spacing: 10) {
            if case .off(_, _, let note?) = page.body {
                Text(note).font(.footnote).foregroundStyle(Neutral.quiet(scheme).color)
            }
            if case .on = page.body, !textSize.isAccessibilitySize {
                HStack(spacing: 10) { buttons }
            } else {
                buttons
            }
        }
    }

    private var buttons: some View {
        ForEach(page.buttons, id: \.title) { button in
            WideButton(title: button.title, isMain: button.isMain, isEnabled: button.isEnabled) { tap(button.action) }
        }
    }
}

// MARK: Switch off

struct SwitchOffSheetView: View {
    var sheet: SwitchOffSheet
    var model: ConnectionsModel
    var id: String
    var close: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let large = textSize.isAccessibilitySize
        // The text scrolls when it does not fit. The three buttons stay at the foot, or at the largest sizes come
        // after the text, so the sheet is never squeezed.
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack(alignment: .top) {
                    Text(sheet.title)
                        .font(.title2.weight(.bold))
                        .foregroundStyle(Neutral.text(scheme).color)
                    Spacer()
                    Button(action: close) {
                        Image(systemName: "xmark")
                            .font(.body.weight(.semibold))
                            .foregroundStyle(Neutral.text(scheme).color)
                            .frame(width: PixelMetrics.minTapTarget, height: PixelMetrics.minTapTarget)
                            .background(ConnectionColors.surface(scheme).color, in: Circle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(String(localized: "Close", bundle: .module))
                }
                Text(sheet.text).foregroundStyle(Neutral.text(scheme).color)
                if let problem = model.switchOffProblem { WarningBox(text: problem) }
                if large { choices }
            }
            .padding(24)
        }
        .safeAreaInset(edge: .bottom) {
            if !large { choices.padding(24) }
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .presentationDetents([.medium, .large])
    }

    private var choices: some View {
        VStack(spacing: 16) {
            ForEach(sheet.choices, id: \.title) { choice in
                WideButton(title: choice.title, isMain: choice.forget == nil,
                           isBusy: choice.forget != nil && model.switchingOff == id) {
                    guard let forget = choice.forget else { return close() }
                    Task { if await model.switchOff(id, forget: forget) { close() } }
                }
            }
        }
    }
}

// MARK: The form

struct SignInFormScreen: View {
    var model: ConnectionsModel
    var id: String
    var back: () -> Void
    var close: () -> Void

    @State private var form: SignInForm?
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let large = textSize.isAccessibilitySize
        // Not a Group: a Group hands `onAppear` to what is in it, so an empty one never makes the form (MAR-97).
        ZStack {
            if let form, form.phase == .switchedOn {
                SwitchedOnContent(form: form, close: close)
                    .padding(ConnectionMetrics.inset)
            } else if let form {
                // At the largest sizes the Back button and "Connect" scroll with the fields, so neither covers them.
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        if large { backRow }
                        SignInFormContent(form: form).padding(ConnectionMetrics.inset)
                        if large { SignInFormButton(form: form).padding(ConnectionMetrics.inset) }
                    }
                }
                .safeAreaInset(edge: .top) {
                    if !large { backRow }
                }
                .safeAreaInset(edge: .bottom) {
                    if !large { SignInFormButton(form: form).padding(ConnectionMetrics.inset) }
                }
            } else {
                // The connection is no longer in the list: the way back, as on its own page.
                Spacer().safeAreaInset(edge: .top) { backRow }
            }
        }
        .screenFrame(scheme)
        .onAppear { if form == nil { form = model.form(id) } }
        // Leaving the form drops what was typed.
        .onDisappear { form = nil }
    }

    private var backRow: some View {
        HStack { BackButton(action: back); Spacer() }.padding(.horizontal, ConnectionMetrics.inset)
    }
}

/// The form above its button: title, the amber box, the fields by section, the lock sentence.
struct SignInFormContent: View {
    @Bindable var form: SignInForm
    @State private var page: LinkPage?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: form.title, subtitle: form.subtitle, back: nil)
            if let warning = form.warning { WarningBox(bold: warning.bold, text: warning.text) }
            ForEach(form.sections) { section in
                VStack(alignment: .leading, spacing: 16) {
                    if let label = section.label { GroupLabel(text: label) }
                    ForEach(section.fields) { field in FieldView(form: form, field: field) { page = LinkPage(url: $0) } }
                }
            }
            LockLine(text: form.lock)
        }
        .disabled(form.isSending)
        #if canImport(SafariServices) && os(iOS)
        .sheet(item: $page) { SafariView(url: $0.url).ignoresSafeArea() }
        #endif
    }
}

/// A page to open, for `.sheet(item:)`.
struct LinkPage: Identifiable {
    var url: URL
    var id: String { url.absoluteString }
}

struct SignInFormButton: View {
    var form: SignInForm

    var body: some View {
        WideButton(title: form.buttonTitle, isMain: true, isEnabled: form.canSend, isBusy: form.isSending) {
            Task { await form.send() }
        }
    }
}

extension EnvironmentValues {
    /// For the picture tests: text fields cannot be drawn off screen, so each is drawn as plain text instead.
    @Entry var fieldsDrawnStill = false
}

/// One field: its label, the input, the help line, and the "where do I get" link.
struct FieldView: View {
    @Bindable var form: SignInForm
    var field: Connection.Field
    var openLink: (URL) -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.fieldsDrawnStill) private var still

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(field.label)
                .font(.footnote)
                .foregroundStyle(Neutral.quiet(scheme).color)
            input
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .foregroundStyle(Neutral.text(scheme).color)
                .padding(.horizontal, 16)
                .frame(height: ConnectionMetrics.field)
                .background(ConnectionColors.surface(scheme).color,
                            in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                .overlay {
                    if form.isOutlined(field) {
                        RoundedRectangle(cornerRadius: 14, style: .continuous)
                            .strokeBorder(ConnectionColors.warningText(scheme).color, lineWidth: 2)
                    }
                }
                .accessibilityLabel(field.label)
            if !field.help.isEmpty {
                Text(field.help)
                    .font(.footnote)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let title = form.linkTitle(field), let link = field.link {
                Button { openLink(link) } label: {
                    Text(title).font(.footnote).underline()
                        .foregroundStyle(Neutral.text(scheme).color)
                }
                .buttonStyle(.plain)
                .frame(minHeight: PixelMetrics.minTapTarget)
            }
        }
    }

    private var text: Binding<String> {
        Binding(get: { form.values[field.name] ?? "" }, set: { form.values[field.name] = $0 })
    }

    private var prompt: Text? {
        field.example.map { Text($0).foregroundStyle(Neutral.quiet(scheme).color) }
    }

    @ViewBuilder private var input: some View {
        if still {
            let typed = form.values[field.name] ?? ""
            Group {
                if typed.isEmpty {
                    Text(field.example ?? "").foregroundStyle(Neutral.quiet(scheme).color)
                } else {
                    Text(field.secret ? String(repeating: "•", count: typed.count) : typed)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        } else if field.secret {
            SecureField(field.label, text: text, prompt: prompt)
        } else {
            TextField(field.label, text: text, prompt: prompt)
        }
    }
}

/// After a sign-in that worked: the avatar large, "<name> is on", and the way back to the conversation.
struct SwitchedOnContent: View {
    var form: SignInForm
    var close: () -> Void
    @Environment(\.memberAvatar) private var avatar
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(spacing: 12) {
            Spacer()
            LivingAvatarView(look: avatar, state: .done, box: ConnectionMetrics.avatar)
            Text(form.switchedOnTitle)
                .font(.title2.weight(.bold))
                .foregroundStyle(Neutral.text(scheme).color)
            Text(form.switchedOnLine)
                .foregroundStyle(Neutral.quiet(scheme).color)
            Spacer()
            WideButton(title: String(localized: "Back to the conversation", bundle: .module), isMain: true, action: close)
        }
        .frame(maxWidth: .infinity)
    }
}

#if canImport(SafariServices) && os(iOS)
/// A page opened in Safari inside the app.
struct SafariView: UIViewControllerRepresentable {
    var url: URL

    func makeUIViewController(context: Context) -> SFSafariViewController { SFSafariViewController(url: url) }
    func updateUIViewController(_ controller: SFSafariViewController, context: Context) {}
}
#endif
