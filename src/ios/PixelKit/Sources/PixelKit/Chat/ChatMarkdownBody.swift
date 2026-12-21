import SwiftUI

/// Marcel's reply as plain formatted text across the full width (ADR-007; `MarkdownView(parts:style: .chat)`): the
/// system font with Dynamic Type, real bold and italic, inline code, links in the text (only http(s), opened through
/// `openURL` when tapped), headings, lists, quotes, code blocks and tables. No bubble and no avatar. The same parser
/// and safety rules as the pixel style (`ItemMarkdown`): HTML stays words, nothing opens by itself, tables are capped.
struct ChatMarkdownBody: View {
    var parts: [ItemMarkdown.Part]

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = ChatPalette(scheme)
        VStack(alignment: .leading, spacing: 8) {
            ForEach(Array(parts.enumerated()), id: \.offset) { _, part in
                block(part, palette: palette)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private func block(_ part: ItemMarkdown.Part, palette: ChatPalette) -> some View {
        switch part.block {
        case .heading(let level, let text):
            // The heading's words and links are one text, so a link in a heading is a link where it stands (MAR-179).
            Self.text(part.spans, plain: text, palette: palette, font: Self.headingFont(level))
                .foregroundStyle(palette.ink.color)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.top, 2)
                .accessibilityAddTraits(.isHeader)
        case .paragraph(let text):
            Self.text(part.spans, plain: text, palette: palette)
                .foregroundStyle(palette.ink.color)
                .fixedSize(horizontal: false, vertical: true)
        case .listItem(let marker, let text, let depth):
            // The words are one text, laid out as a paragraph is, so a link in a list item has its own frame (MAR-179).
            // The marker is drawn beside it and hidden from VoiceOver, as before.
            Self.text(part.spans, plain: text, palette: palette)
                .foregroundStyle(palette.ink.color)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.leading, 22)
                .overlay(alignment: .topLeading) {
                    Text(marker.trimmingCharacters(in: .whitespaces))
                        .font(.body)
                        .foregroundStyle(palette.muted.color)
                        .accessibilityHidden(true)
                }
                .padding(.leading, CGFloat(depth) * 18)
        case .quote(let text):
            Self.text(part.spans, plain: text, palette: palette)
                .foregroundStyle(palette.muted.color)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.leading, 10)
                .overlay(alignment: .leading) {
                    Rectangle().fill(palette.line.color).frame(width: 3)
                }
        case .code(let text):
            Text(text)
                .font(.system(.footnote, design: .monospaced))
                .foregroundStyle(palette.ink.color)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(10)
                .background(palette.well.color, in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(palette.line.color, lineWidth: 1))
        case .table(let header, let rows):
            ChatTable(header: header, rows: rows, cells: part.cells)
        case .rule:
            Rectangle().fill(palette.line.color).frame(height: 1)
                .accessibilityHidden(true)
        }
    }

    /// The font of a heading's words, by its level.
    static func headingFont(_ level: Int) -> Font {
        level <= 1 ? .title3.weight(.bold) : level == 2 ? .headline : .subheadline.weight(.bold)
    }

    /// One paragraph, heading, list item, quote or cell with its inline style, as a single `Text` (VoiceOver reads it and
    /// offers its links). The font is the base of the words; bold and italic are added to it.
    static func text(_ spans: [ItemMarkdown.Span], plain: String, palette: ChatPalette, font: Font = .body) -> Text {
        guard !spans.isEmpty else { return Text(plain).font(font) }
        return Text(attributed(spans, palette: palette, font: font))
    }

    static func attributed(_ spans: [ItemMarkdown.Span], palette: ChatPalette, font: Font = .body) -> AttributedString {
        var result = AttributedString()
        for span in spans {
            var piece = AttributedString(span.text)
            var face = font
            if span.code { face = .system(.body, design: .monospaced) }
            if span.bold { face = face.bold() }
            if span.italic { face = face.italic() }
            piece.font = face
            if let url = span.link {
                piece.link = url
                piece.foregroundColor = palette.ink.color
                piece.underlineStyle = .single
            }
            result += piece
        }
        return result
    }
}

/// A table in a reply: a header row in bold, thin rules, at most `MarkdownLimits.tableRows` rows (the rest counted).
/// Wider than the screen, it scrolls sideways; at accessibility text sizes each row becomes a "column: value" card.
/// A row is one element for VoiceOver: its first cell (or its card) speaks the whole row, and the links in the row are
/// offered on it as "Open <link>" (MAR-104, MAR-179).
struct ChatTable: View {
    var header: [String]
    var rows: [[String]]
    /// Each cell's words with their links, the header row first (`ItemMarkdown.Part.cells`). Empty: the plain cells.
    var cells: [[[ItemMarkdown.Span]]] = []

    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var dynamicType
    @Environment(\.openURL) private var openURL

    var shown: [[String]] { Array(rows.prefix(MarkdownLimits.tableRows)) }
    var more: Int { max(0, rows.count - MarkdownLimits.tableRows) }

    private func cell(_ row: [String], _ column: Int) -> String { column < row.count ? row[column] : "" }

    func spoken(_ row: [String]) -> String {
        header.indices.map { "\(header[$0]): \(cell(row, $0).isEmpty ? "empty" : cell(row, $0))" }
            .joined(separator: ", ")
    }

    /// The words of one cell. Row -1 is the header; body rows are counted from 0.
    private func text(_ row: Int, _ column: Int, font: Font, palette: ChatPalette) -> Text {
        let plain = row < 0 ? header[column] : cell(shown[row], column)
        let spans = cells.indices.contains(row + 1) && cells[row + 1].indices.contains(column) ? cells[row + 1][column] : []
        return ChatMarkdownBody.text(spans, plain: plain, palette: palette, font: font)
    }

    /// The web links in one body row, in reading order.
    private func links(_ row: Int) -> [ItemMarkdown.Link] {
        guard cells.indices.contains(row + 1) else { return [] }
        return cells[row + 1].flatMap(ChatTable.links(in:))
    }

    /// The web links in one cell's words. Words of one link that are split by style (bold inside it) make one link.
    static func links(in spans: [ItemMarkdown.Span]) -> [ItemMarkdown.Link] {
        var found: [ItemMarkdown.Link] = []
        var inLink = false
        for span in spans {
            guard let url = span.link else {
                inLink = false
                continue
            }
            if inLink, let last = found.last, last.url == url {
                found[found.count - 1].title += span.text
            } else {
                found.append(.init(title: span.text, url: url))
            }
            inLink = true
        }
        return found.map { .init(title: $0.title.trimmingCharacters(in: .whitespacesAndNewlines), url: $0.url) }
    }

    var body: some View {
        let palette = ChatPalette(scheme)
        VStack(alignment: .leading, spacing: 4) {
            if dynamicType.isAccessibilitySize {
                ForEach(shown.indices, id: \.self) { index in
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(header.indices, id: \.self) { column in
                            (Text("\(header[column]): ").font(.subheadline)
                                + text(index, column, font: .subheadline, palette: palette))
                                .foregroundStyle(palette.ink.color)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(8)
                    .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(palette.line.color, lineWidth: 1))
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(spoken(shown[index]))
                    .modifier(OpenLinks(links: links(index), open: { openURL($0) }))
                }
            } else {
                ViewThatFits(in: .horizontal) {
                    grid(palette)
                    ScrollView(.horizontal) { grid(palette) }
                }
            }
            if more > 0 {
                Text("…and \(more.formatted(.number.locale(Locale(identifier: "en_GB")))) more \(more == 1 ? "row" : "rows").")
                    .font(.footnote)
                    .foregroundStyle(palette.muted.color)
            }
        }
    }

    private func grid(_ palette: ChatPalette) -> some View {
        Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 4) {
            GridRow {
                ForEach(header.indices, id: \.self) { column in
                    text(-1, column, font: .footnote.weight(.bold), palette: palette)
                        .foregroundStyle(palette.muted.color)
                        .fixedSize()
                }
            }
            .accessibilityHidden(true)
            Rectangle().fill(palette.line.color).frame(height: 1).gridCellUnsizedAxes(.horizontal)
                .accessibilityHidden(true)
            ForEach(shown.indices, id: \.self) { index in
                GridRow {
                    ForEach(header.indices, id: \.self) { column in
                        text(index, column, font: .subheadline, palette: palette)
                            .foregroundStyle(palette.ink.color)
                            .fixedSize()
                            .modifier(RowSpeech(first: column == 0, spoken: spoken(shown[index]), links: links(index),
                                                open: { openURL($0) }))
                    }
                }
                Rectangle().fill(palette.line.color).frame(height: 1).gridCellUnsizedAxes(.horizontal)
                    .accessibilityHidden(true)
            }
        }
    }
}

/// A table row's cell for VoiceOver: the first cell speaks the whole row and offers the row's links; the other cells are
/// hidden, so the row is read once.
private struct RowSpeech: ViewModifier {
    var first: Bool
    var spoken: String
    var links: [ItemMarkdown.Link]
    var open: (URL) -> Void

    func body(content: Content) -> some View {
        guard first else { return AnyView(content.accessibilityHidden(true)) }
        return AnyView(content.accessibilityLabel(spoken).modifier(OpenLinks(links: links, open: open)))
    }
}

/// Each web link as a VoiceOver action of the element it is on ("Open Bins"), opened through `open` like a tap.
private struct OpenLinks: ViewModifier {
    var links: [ItemMarkdown.Link]
    var open: (URL) -> Void

    func body(content: Content) -> some View {
        links.reduce(AnyView(content)) { view, link in
            AnyView(view.accessibilityAction(named: "Open \(link.title)") { open(link.url) })
        }
    }
}
