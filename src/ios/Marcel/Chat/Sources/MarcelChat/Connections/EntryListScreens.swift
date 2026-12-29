import MarcelCore
import PixelKit
import SwiftUI

/// A connection's lists on its own screen: one card per list, its label and the names of the member's entries.
struct ListLines: View {
    var lines: [ConnectionPage.ListLine]
    var open: (String) -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        ForEach(lines) { line in
            VStack(alignment: .leading, spacing: 8) {
                GroupLabel(text: line.title)
                RowCard(items: [line]) { line in
                    Button { open(line.id) } label: {
                        SignedRow(chevron: true) {
                            EmptyView()
                        } words: {
                            Text(line.detail).foregroundStyle(Neutral.text(scheme).color)
                        }
                        .padding(.horizontal, 16)
                        .padding(.vertical, 12)
                        .frame(minHeight: PixelMetrics.minTapTarget)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(line.title + ": " + line.detail)
                }
            }
        }
    }
}

// MARK: The list

/// One list of a connection (`design/connection-list-screen`, screen 1): the entries with their links, and "Add".
struct EntryListScreen: View {
    var model: ConnectionsModel
    var id: String
    var list: String
    var back: () -> Void
    /// Opens an entry, or a new one for nil.
    var open: (String?) -> Void

    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let large = textSize.isAccessibilitySize
        Group {
            if let page = model.listPage(id, list: list) {
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        EntryListContent(page: page, back: back, open: open).padding(ConnectionMetrics.inset)
                        if large { addButton(page) }
                    }
                }
                .safeAreaInset(edge: .bottom) {
                    if !large { addButton(page) }
                }
            } else {
                Spacer().safeAreaInset(edge: .top) {
                    HStack { BackButton(action: back); Spacer() }.padding(.horizontal, ConnectionMetrics.inset)
                }
            }
        }
        .screenFrame(scheme)
    }

    private func addButton(_ page: EntryListPage) -> some View {
        WideButton(title: page.addTitle, isMain: true) { open(nil) }.padding(ConnectionMetrics.inset)
    }
}

/// The list above its button: title, grey line, then the entries in one card, or the empty sentence.
struct EntryListContent: View {
    var page: EntryListPage
    var back: (() -> Void)?
    var open: (String?) -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: page.title, subtitle: page.subtitle, back: back)
            if page.rows.isEmpty {
                Text(page.emptySentence).foregroundStyle(Neutral.quiet(scheme).color)
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    GroupLabel(text: page.groupLabel)
                    RowCard(items: page.rows) { row in
                        Button { open(row.id) } label: {
                            SignedRow(chevron: true) {
                                EmptyView()
                            } words: {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(row.name)
                                        .font(.body.weight(.semibold))
                                        .foregroundStyle(Neutral.text(scheme).color)
                                    Text(row.detail)
                                        .font(.subheadline)
                                        .foregroundStyle(Neutral.quiet(scheme).color)
                                        // One line, cut in the middle; large text takes more lines, never an ellipsis.
                                        .lineLimit(textSize.isAccessibilitySize ? nil : 1)
                                        .truncationMode(.middle)
                                        .fixedSize(horizontal: false, vertical: textSize.isAccessibilitySize)
                                }
                            }
                            .padding(.horizontal, 16)
                            .padding(.vertical, 10)
                            .frame(minHeight: PixelMetrics.minTapTarget + 12)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityElement(children: .combine)
                    }
                }
            }
        }
    }
}

// MARK: Add, rename, remove

/// Adding an entry (`entry` nil), or renaming or removing one (`design/connection-list-screen`, screens 2 and 3).
/// Goes back to the list once it went through.
struct EntryEditorScreen: View {
    var model: ConnectionsModel
    var id: String
    var list: String
    var entry: String?
    var back: () -> Void

    @State private var editor: EntryEditor?
    @State private var asking = false
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var textSize

    var body: some View {
        let large = textSize.isAccessibilitySize
        ZStack {
            if let editor {
                ScrollView {
                    VStack(alignment: .leading, spacing: 0) {
                        if large { backRow }
                        EntryEditorContent(editor: editor).padding(ConnectionMetrics.inset)
                        if large { buttons(editor) }
                    }
                }
                .safeAreaInset(edge: .top) {
                    if !large { backRow }
                }
                .safeAreaInset(edge: .bottom) {
                    if !large { buttons(editor) }
                }
                .confirmationDialog(editor.removeQuestion, isPresented: $asking, titleVisibility: .visible) {
                    Button(String(localized: "Remove", bundle: .module), role: .destructive) { Task { await editor.remove() } }
                    Button(String(localized: "Keep it", bundle: .module), role: .cancel) {}
                }
                .onChange(of: editor.phase) { _, phase in if phase == .done { back() } }
            } else {
                Spacer().safeAreaInset(edge: .top) { backRow }
            }
        }
        .screenFrame(scheme)
        .onAppear { if editor == nil { editor = model.editor(id, list: list, entry: entry) } }
        // Leaving drops what was typed.
        .onDisappear { editor = nil }
    }

    private var backRow: some View {
        HStack { BackButton(action: back); Spacer() }.padding(.horizontal, ConnectionMetrics.inset)
    }

    private func buttons(_ editor: EntryEditor) -> some View {
        EntryEditorButtons(editor: editor) { asking = true }.padding(ConnectionMetrics.inset)
    }
}

/// The title, the amber box when the service did not take it, and the fields.
struct EntryEditorContent: View {
    @Bindable var editor: EntryEditor
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: editor.title, subtitle: nil, back: nil)
            if let warning = editor.warning { WarningBox(text: warning) }
            VStack(alignment: .leading, spacing: 16) {
                EntryField(label: editor.nameLabel, text: $editor.name, example: editor.nameExample)
                if editor.isAdding {
                    EntryField(label: editor.valueLabel, text: $editor.value, example: editor.valueExample,
                               help: editor.valueHelp, isSecret: editor.list.value.secret, isLink: true)
                } else {
                    EntryField(label: editor.valueLabel, text: .constant(editor.valueShown), help: editor.valueNote,
                               isFixed: true)
                }
            }
        }
        .disabled(editor.isSending)
    }
}

/// "Add" or "Save the name", and under it the quiet "Remove this calendar".
struct EntryEditorButtons: View {
    var editor: EntryEditor
    var askToRemove: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(spacing: 10) {
            WideButton(title: editor.buttonTitle, isMain: true, isEnabled: editor.canSend,
                       isBusy: editor.isSending && !editor.isRemoving) {
                Task { await editor.send() }
            }
            if !editor.isAdding {
                Button(action: askToRemove) {
                    Text(editor.removeTitle)
                        .font(.body)
                        .foregroundStyle(Neutral.text(scheme).color)
                        .frame(maxWidth: .infinity, minHeight: PixelMetrics.minTapTarget)
                }
                .buttonStyle(.plain)
                .disabled(editor.isSending)
            }
        }
    }
}

/// One field: its label, the input (or the fixed text of a link that cannot be changed), and the help line.
struct EntryField: View {
    var label: String
    @Binding var text: String
    var example: String?
    var help = ""
    var isSecret = false
    /// A link is typed with the keyboard for addresses.
    var isLink = false
    /// Shown, never changed.
    var isFixed = false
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
                .foregroundStyle((isFixed ? Neutral.quiet(scheme) : Neutral.text(scheme)).color)
                .padding(.horizontal, 16)
                .frame(minHeight: ConnectionMetrics.field)
                .background(ConnectionColors.surface(scheme).color,
                            in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                .accessibilityLabel(label)
            if !help.isEmpty {
                Text(help)
                    .font(.footnote)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    @ViewBuilder private var input: some View {
        if still || isFixed {
            Group {
                if text.isEmpty {
                    Text(example ?? "").foregroundStyle(Neutral.quiet(scheme).color)
                } else {
                    Text(isSecret ? String(repeating: "•", count: text.count) : text)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 12)
            .textSelection(.enabled)
        } else if isSecret {
            SecureField(label, text: $text, prompt: example.map { Text($0).foregroundStyle(Neutral.quiet(scheme).color) })
        } else {
            TextField(label, text: $text, prompt: example.map { Text($0).foregroundStyle(Neutral.quiet(scheme).color) })
                #if os(iOS)
                .keyboardType(isLink ? .URL : .default)
                #endif
        }
    }
}
