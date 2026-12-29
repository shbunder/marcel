import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI

/// One row of the sheet behind the avatar: a small sign, a title, a grey second line, and a chevron when the row opens
/// something (a screen, or the question before disconnecting).
struct PhoneSheetRow: Identifiable, Equatable {
    enum ID: Equatable { case connections, settings, thisPhone, disconnect, widget }

    var id: ID
    var sign: String
    var title: String
    var line: String
    var opens: Bool

    /// The rows (ADR-015): "Connections" when the member has them, "Settings", "This phone" with the backend's address
    /// and since when it is paired, and "Disconnect this phone".
    static func rows(phone: PairedBackend?, connectionsLine: String?, locale: Locale = .autoupdatingCurrent,
                     timeZone: TimeZone = .autoupdatingCurrent) -> [PhoneSheetRow] {
        var rows: [PhoneSheetRow] = []
        if let connectionsLine {
            rows.append(PhoneSheetRow(id: .connections, sign: "link", title: String(localized: "Connections", bundle: .module),
                                      line: connectionsLine,
                                      opens: true))
        }
        rows.append(PhoneSheetRow(id: .settings, sign: "gearshape", title: String(localized: "Settings", bundle: .module),
                                  line: String(localized: "Look, name and tone", bundle: .module),
                                  opens: true))
        rows.append(PhoneSheetRow(id: .thisPhone, sign: "iphone", title: String(localized: "This phone", bundle: .module),
                                  line: thisPhone(phone, locale: locale, timeZone: timeZone), opens: false))
        rows.append(PhoneSheetRow(id: .disconnect, sign: "iphone.slash", title: String(localized: "Disconnect this phone", bundle: .module),
                                  line: String(localized: "You need a new link to connect again", bundle: .module), opens: true))
        return rows
    }

    private static func thisPhone(_ phone: PairedBackend?, locale: Locale, timeZone: TimeZone) -> String {
        guard let phone else { return String(localized: "Not connected", bundle: .module) }
        let address = PhoneSheet.address(phone.address)
        guard let since = phone.pairedAt else { return address }
        var style = Date.FormatStyle(date: .long, time: .omitted, locale: locale)
        style.timeZone = timeZone
        return String(localized: "\(address) · since \(since.formatted(style))", bundle: .module)
    }
}

/// Behind the avatar (wireframe A): the avatar and the assistant's name with a close button, then one card of rows.
/// Only as tall as what is in it; what does not fit the screen scrolls.
struct PhoneSheet: View {
    var name: String
    var phone: PairedBackend?
    var connections: ConnectionsModel?
    var openConnections: () -> Void = {}
    var openSettings: () -> Void = {}
    var close: () -> Void = {}
    var disconnect: () -> Void

    @State private var confirming = false
    @State private var height: CGFloat?
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        // In a scroll view the content gets the height it asks for, also while the sheet is still half the screen.
        ScrollView {
            PhoneSheetContent(name: name, rows: PhoneSheetRow.rows(phone: phone, connectionsLine: connections?.sheetLine),
                              close: close) { row in
                switch row {
                case .connections: openConnections()
                case .settings: openSettings()
                case .disconnect: confirming = true
                case .thisPhone, .widget: break
                }
            }
            .onGeometryChange(for: CGFloat.self, of: { $0.size.height }) { height = $0 }
        }
        .scrollBounceBehavior(.basedOnSize)
        .task { await connections?.load() }
        .confirmationDialog(String(localized: "Disconnect this phone?", bundle: .module), isPresented: $confirming, titleVisibility: .visible) {
            Button(String(localized: "Disconnect", bundle: .module), role: .destructive, action: disconnect)
        } message: {
            Text("To connect it again you need a new link from the person who runs Marcel at home.", bundle: .module)
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .presentationDetents(Self.detents(height: height))
    }

    /// As tall as the content once it is measured; half the screen for the moment before.
    nonisolated static func detents(height: CGFloat?) -> Set<PresentationDetent> {
        height.map { [.height($0)] } ?? [.medium]
    }

    /// The backend's address as a person reads it: no scheme for https, the port when there is one.
    nonisolated static func address(_ url: URL) -> String {
        guard let host = url.host() else { return url.absoluteString }
        let scheme = url.scheme == "https" ? "" : "\(url.scheme ?? "")://"
        let port = url.port.map { ":\($0)" } ?? ""
        let path = url.path() == "/" ? "" : url.path()
        return scheme + host + port + path
    }
}

/// What the sheet draws, without the sheet around it (the snapshot tests draw this).
struct PhoneSheetContent: View {
    var name: String
    var rows: [PhoneSheetRow]
    var close: () -> Void
    var tap: (PhoneSheetRow.ID) -> Void

    @Environment(\.memberAvatar) private var avatar
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            HStack(spacing: 12) {
                // Still: the sheet is about the places, not the animal.
                AvatarStillView(look: avatar, box: 48)
                    .accessibilityHidden(true)
                Text(name)
                    .font(.title3.weight(.bold))
                    .foregroundStyle(Neutral.text(scheme).color)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 0)
                Button(action: close) {
                    Image(systemName: "xmark")
                        .font(.footnote.weight(.bold))
                        .staysInItsCircle()
                        .foregroundStyle(Neutral.quiet(scheme).color)
                        .frame(width: 30, height: 30)
                        .background(ConnectionColors.surface(scheme).color, in: Circle())
                        .frame(width: PixelMetrics.minTapTarget, height: PixelMetrics.minTapTarget)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(String(localized: "Close", bundle: .module))
            }
            RowCard(items: rows) { row in
                SheetRowView(row: row) { tap(row.id) }
            }
        }
        .padding(.horizontal, ConnectionMetrics.inset)
        .padding(.top, ConnectionMetrics.inset)
        .padding(.bottom, 8)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// One row in the card. A row that opens something is a button with a chevron; "This phone" only shows, and its
/// address can be selected.
struct SheetRowView: View {
    var row: PhoneSheetRow
    var tap: () -> Void

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        if row.opens {
            Button(action: tap) { content }
                .buttonStyle(.plain)
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(.isButton)
        } else {
            content.accessibilityElement(children: .combine)
        }
    }

    private var content: some View {
        SignedRow(chevron: row.opens) {
            RowSign(name: row.sign)
        } words: {
            VStack(alignment: .leading, spacing: 2) {
                Text(row.title)
                    .font(.body.weight(.semibold))
                    .foregroundStyle(Neutral.text(scheme).color)
                Text(row.line)
                    .font(.footnote)
                    .foregroundStyle(Neutral.quiet(scheme).color)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .frame(minHeight: PixelMetrics.minTapTarget)
        .contentShape(Rectangle())
    }
}
