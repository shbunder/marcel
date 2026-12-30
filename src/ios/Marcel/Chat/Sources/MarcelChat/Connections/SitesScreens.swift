import MarcelCore
import PixelKit
import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

// MARK: The section

/// "Sites Marcel signs in to" on the page of the connection that says `sites`: the kept sites, and "Add a site".
/// Nothing shows until the list is there, and nothing at all for a child, whom the home server refuses.
struct SitesSection: View {
    var model: SitesModel
    var add: () -> Void
    /// The picture tests give a model that has loaded already.
    var loads = true
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            switch model.phase {
            case .loading, .notForYou:
                EmptyView()
            case .failed(let sentence):
                GroupLabel(text: model.title)
                WarningBox(text: sentence)
                WideButton(title: String(localized: "Try again", bundle: .module), isMain: false) {
                    Task { await model.load() }
                }
            case .loaded:
                GroupLabel(text: model.title)
                if model.rows.isEmpty {
                    Text(model.emptySentence)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    RowCard(items: model.rows) { row in SiteRowView(model: model, row: row) }
                }
                WideButton(title: model.addTitle, isMain: false, action: add).padding(.top, 8)
            }
        }
        .task { if loads { await model.load() } }
    }
}

/// One kept site: its name and user name, its state, a field when it needs a password or a code, and "Forget".
struct SiteRowView: View {
    var model: SitesModel
    var row: SitesModel.Row
    /// Emptied the moment it is sent.
    @State private var typed = ""
    @State private var asking = false
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            PairRow {
                VStack(alignment: .leading, spacing: 2) {
                    Text(row.name)
                        .font(.body.weight(.semibold))
                        .foregroundStyle(Neutral.text(scheme).color)
                    Text(row.userName)
                        .font(.subheadline)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                }
                .accessibilityElement(children: .combine)
            } second: {
                Button { asking = true } label: {
                    Text("Forget", bundle: .module)
                        .font(.subheadline)
                        .foregroundStyle(Neutral.text(scheme).color)
                        .frame(minHeight: PixelMetrics.minTapTarget)
                }
                .buttonStyle(.plain)
                .disabled(model.busy == row.id)
                .accessibilityLabel(String(localized: "Forget \(row.name)", bundle: .module))
            }
            if let state = row.state {
                Text(state)
                    .font(.subheadline)
                    .foregroundStyle((row.needsYou ? ConnectionColors.warningText(scheme) : Neutral.quiet(scheme)).color)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if row.asks != .nothing {
                SiteField(label: row.asks == .code ? String(localized: "Code", bundle: .module)
                                                   : String(localized: "Password", bundle: .module),
                          text: $typed, kind: row.asks == .code ? .code : .password, onCard: true)
                WideButton(title: row.asks == .code ? String(localized: "Send", bundle: .module)
                                                    : String(localized: "Save", bundle: .module),
                           isMain: true, isEnabled: !typed.isEmpty, isBusy: model.busy == row.id) {
                    Task {
                        let take = { let t = typed; typed = ""; return t }
                        if row.asks == .code { await model.code(row.id, take: take) }
                        else { await model.typeAgain(row.id, take: take) }
                    }
                }
            }
            if let problem = model.problems[row.id] { WarningBox(text: problem) }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .confirmationDialog(model.forgetQuestion(row), isPresented: $asking, titleVisibility: .visible) {
            Button(String(localized: "Forget", bundle: .module), role: .destructive) {
                Task { await model.forget(row.id) }
            }
            Button(String(localized: "Keep it", bundle: .module), role: .cancel) {}
        } message: {
            Text(model.forgetNote(row))
        }
    }
}

// MARK: Adding a site

/// Adding a site, step by step. Leaving the screen closes the set-up at home and drops what was typed.
struct SiteSetUpScreen: View {
    var model: ConnectionsModel
    var back: () -> Void

    @State private var setUp: SiteSetUp?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        ZStack {
            if let setUp {
                ScrollView {
                    VStack(alignment: .leading, spacing: 24) {
                        HStack { BackButton(action: back); Spacer() }
                        SiteSetUpContent(setUp: setUp)
                        SiteSetUpButtons(setUp: setUp, done: back)
                    }
                    .padding(ConnectionMetrics.inset)
                }
            } else {
                Spacer().safeAreaInset(edge: .top) {
                    HStack { BackButton(action: back); Spacer() }.padding(.horizontal, ConnectionMetrics.inset)
                }
            }
        }
        .screenFrame(scheme)
        .onAppear { if setUp == nil { setUp = model.sites?.setUp() } }
        .onDisappear {
            let leaving = setUp
            setUp = nil
            Task { await leaving?.cancel() }
        }
    }
}

/// The words and fields of the step the set-up is at.
struct SiteSetUpContent: View {
    @Bindable var setUp: SiteSetUp
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            switch setUp.step {
            case .address:
                ScreenHeader(title: setUp.title, subtitle: setUp.addressIntro, back: nil)
                warning
                SiteField(label: setUp.addressLabel, text: $setUp.address, kind: .address,
                          example: "https://shop.example")
                if setUp.isSending {
                    HStack(spacing: 10) {
                        ProgressView().controlSize(.small)
                        Text(setUp.lookingLine).font(.subheadline).foregroundStyle(Neutral.quiet(scheme).color)
                    }
                }
            case .name(let name, let picture, let first):
                SitePicture(data: picture, label: String(localized: "The sign-in page", bundle: .module))
                question(name, first: first)
                if name.foreign { WarningBox(text: setUp.foreignWarning) }
                warning
                if first { goodToKnow }
            case .signIn(let name):
                signInHeader(name)
                warning
                VStack(alignment: .leading, spacing: 16) {
                    SiteField(label: setUp.userNameLabel, text: $setUp.userName, kind: .userName)
                    SiteField(label: setUp.passwordLabel, text: $setUp.password, kind: .password)
                }
                LockLine(text: setUp.lock)
            case .code:
                ScreenHeader(title: setUp.title, subtitle: setUp.codeLine, back: nil)
                warning
                SiteField(label: setUp.codeLabel, text: $setUp.code, kind: .code)
            case .signedIn(let picture):
                SitePicture(data: picture, label: String(localized: "The page after signing in", bundle: .module))
                VStack(alignment: .leading, spacing: 8) {
                    Text(setUp.signedInQuestion)
                        .font(.title2.weight(.bold))
                        .foregroundStyle(Neutral.text(scheme).color)
                        .accessibilityAddTraits(.isHeader)
                    Text(setUp.signedInHelp)
                        .font(.subheadline)
                        .foregroundStyle(Neutral.quiet(scheme).color)
                }
                .fixedSize(horizontal: false, vertical: true)
                warning
            case .finished:
                ScreenHeader(title: setUp.finishedTitle, subtitle: setUp.finishedLine, back: nil)
            }
        }
        .disabled(setUp.isSending)
    }

    /// "Your sign-in at" over the name, which stays on one line and grows smaller rather than being broken or
    /// hyphenated: the member must read it exactly.
    private func signInHeader(_ name: SiteName) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(setUp.signInAt)
                .font(.largeTitle.weight(.bold))
                .fixedSize(horizontal: false, vertical: true)
            Text(verbatim: name.shownName)
                .font(.title.weight(.heavy))
                .lineLimit(1)
                .minimumScaleFactor(0.3)
        }
        .foregroundStyle(Neutral.text(scheme).color)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(setUp.title)
        .accessibilityAddTraits(.isHeader)
    }

    @ViewBuilder private var warning: some View {
        if let warning = setUp.warning { WarningBox(text: warning) }
    }

    /// "Your password will be used only at **login.shop.test**. Is that right?", large.
    private func question(_ name: SiteName, first: Bool) -> some View {
        var words = AttributedString(setUp.question(first: first) + " ")
        var shown = AttributedString(name.shownName)
        shown.font = .title2.weight(.heavy)
        words += shown
        words += AttributedString(". " + setUp.isThatRight)
        return Text(words)
            .font(.title2)
            .foregroundStyle(Neutral.text(scheme).color)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityAddTraits(.isHeader)
    }

    /// Said once, the same for every site: what signing in gives.
    private var goodToKnow: some View {
        VStack(alignment: .leading, spacing: 8) {
            GroupLabel(text: setUp.goodToKnow)
            RowCard(items: setUp.whatSigningInGives.map(Sentence.init)) { sentence in
                Text(sentence.text)
                    .font(.subheadline)
                    .foregroundStyle(Neutral.text(scheme).color)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
            }
        }
    }

    private struct Sentence: Identifiable {
        var text: String
        var id: String { text }
    }
}

/// The buttons of the step the set-up is at.
struct SiteSetUpButtons: View {
    var setUp: SiteSetUp
    /// Back to the connection's page.
    var done: () -> Void

    var body: some View {
        VStack(spacing: 10) {
            switch setUp.step {
            case .address:
                WideButton(title: setUp.lookTitle, isMain: true, isEnabled: setUp.canLook, isBusy: setUp.isSending) {
                    Task { await setUp.look() }
                }
            case .name:
                WideButton(title: setUp.yes, isMain: true, isBusy: setUp.isSending) { Task { await setUp.yesToName() } }
                WideButton(title: setUp.no, isMain: false, isEnabled: !setUp.isSending) {
                    Task { await setUp.noToName() }
                }
            case .signIn:
                WideButton(title: setUp.signInTitle, isMain: true, isEnabled: setUp.canSignIn,
                           isBusy: setUp.isSending) { Task { await setUp.signIn() } }
            case .code:
                WideButton(title: setUp.sendTitle, isMain: true, isEnabled: setUp.canSendCode,
                           isBusy: setUp.isSending) { Task { await setUp.sendCode() } }
            case .signedIn:
                WideButton(title: setUp.yes, isMain: true, isBusy: setUp.isSending) { Task { await setUp.signedIn(true) } }
                WideButton(title: setUp.no, isMain: false, isEnabled: !setUp.isSending) {
                    Task { await setUp.signedIn(false) }
                }
            case .finished:
                WideButton(title: setUp.doneTitle, isMain: true, action: done)
            }
        }
    }
}

/// A picture the home server took of the site's page. Kept only while it shows.
struct SitePicture: View {
    var data: Data?
    var label: String
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        #if canImport(UIKit)
        if let data, let image = UIImage(data: data) {
            Image(uiImage: image)
                .resizable()
                .scaledToFit()
                .frame(maxWidth: .infinity, maxHeight: 280)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .strokeBorder(Neutral.quiet(scheme).color.opacity(0.4), lineWidth: 1)
                }
                .accessibilityLabel(label)
        }
        #endif
    }
}

/// A field of the sites screens: nothing corrected or capitalised, and the kind iOS needs to offer the phone's saved
/// passwords and the code it received.
struct SiteField: View {
    enum Kind { case address, userName, password, code }

    var label: String
    @Binding var text: String
    var kind: Kind
    var example: String?
    /// In a row card, whose colour is the field's own: the field then takes the page's background.
    var onCard = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.fieldsDrawnStill) private var still

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label)
                .font(.footnote)
                .foregroundStyle(Neutral.quiet(scheme).color)
            input
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .foregroundStyle(Neutral.text(scheme).color)
                .padding(.horizontal, 16)
                .frame(minHeight: ConnectionMetrics.field)
                .background((onCard ? Neutral.background(scheme) : ConnectionColors.surface(scheme)).color,
                            in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                .accessibilityLabel(label)
        }
    }

    @ViewBuilder private var input: some View {
        if still {
            Group {
                if text.isEmpty {
                    Text(example ?? "").foregroundStyle(Neutral.quiet(scheme).color)
                } else {
                    Text(kind == .password ? String(repeating: "•", count: text.count) : text)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 12)
        } else if kind == .password {
            SecureField(label, text: $text, prompt: prompt)
                #if os(iOS)
                .textContentType(.password)
                #endif
        } else {
            TextField(label, text: $text, prompt: prompt)
                #if os(iOS)
                .textContentType(contentType)
                .keyboardType(kind == .address ? .URL : .default)
                #endif
        }
    }

    private var prompt: Text? { example.map { Text($0).foregroundStyle(Neutral.quiet(scheme).color) } }

    #if os(iOS)
    private var contentType: UITextContentType {
        switch kind {
        case .address: .URL
        case .userName: .username
        case .password: .password
        case .code: .oneTimeCode
        }
    }
    #endif
}
