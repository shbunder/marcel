import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI

/// What belongs to this phone and not to the member's Marcel (PROFILE-1): whether it shows notifications, and whether
/// Face ID locks the app. The app wires it to iOS and to its lock; the tests by hand.
@MainActor
@Observable
public final class PhoneSettings {
    /// What iOS says about Marcel's notifications on this phone.
    public enum Notifications: Equatable, Sendable {
        case on, off, notAsked

        var word: String {
            switch self {
            case .on: String(localized: "On", bundle: .module)
            case .off: String(localized: "Off", bundle: .module)
            case .notAsked: String(localized: "Not asked yet", bundle: .module)
            }
        }
    }

    /// Nil until iOS has been asked.
    public private(set) var notifications: Notifications?
    /// Face ID (or the passcode) before the app opens.
    public var faceID: Bool {
        didSet { if faceID != oldValue { lock(faceID) } }
    }
    /// Marcel in the Dynamic Island and on the lock screen (MAR-372). On until the member turns it off.
    public var island: Bool {
        didSet { if island != oldValue { switchIsland(island) } }
    }

    @ObservationIgnored private let read: () async -> Notifications
    @ObservationIgnored private let lock: (Bool) -> Void
    @ObservationIgnored private let switchIsland: (Bool) -> Void
    /// iOS's own settings for Marcel's notifications: only iOS can turn them on or off.
    @ObservationIgnored let openNotifications: () -> Void

    public init(faceID: Bool, lock: @escaping (Bool) -> Void, notifications: @escaping () async -> Notifications,
                openNotifications: @escaping () -> Void, island: Bool = true,
                switchIsland: @escaping (Bool) -> Void = { _ in }) {
        self.faceID = faceID
        self.lock = lock
        self.island = island
        self.switchIsland = switchIsland
        read = notifications
        self.openNotifications = openNotifications
    }

    /// Asks iOS again: the member may have changed it in iOS's settings meanwhile.
    public func refresh() async { notifications = await read() }

    /// For screens and tests that have no phone behind them: Face ID on, notifications never asked.
    public static func standIn() -> PhoneSettings {
        PhoneSettings(faceID: true, lock: { _ in }, notifications: { .notAsked }, openNotifications: {})
    }
}

/// One row of "This phone".
struct ThisPhoneRow: Identifiable, Equatable {
    enum ID: Equatable { case notifications, faceID, island, widget, homeServer, disconnect }

    var id: ID
    var title: String
    var value: String

    /// Notifications, Face ID, Marcel in the Dynamic Island (MAR-372), the Home Screen widget and the home server this phone talks to, in one card. Quiet
    /// hours come with the backend that keeps them; until then there is no row (PROFILE-1).
    static func rows(notifications: PhoneSettings.Notifications?, phone: PairedBackend?) -> [ThisPhoneRow] {
        [
            ThisPhoneRow(id: .notifications, title: String(localized: "Notifications", bundle: .module), value: notifications?.word ?? ""),
            ThisPhoneRow(id: .faceID, title: String(localized: "Face ID", bundle: .module), value: ""),
            ThisPhoneRow(id: .island, title: String(localized: "Dynamic Island", bundle: .module), value: ""),
            ThisPhoneRow(id: .widget, title: String(localized: "Home Screen widget", bundle: .module), value: ""),
            ThisPhoneRow(id: .homeServer, title: String(localized: "Home server", bundle: .module),
                         value: phone.map { address($0.address) } ?? String(localized: "Not connected", bundle: .module)),
        ]
    }

    /// The backend's address as a person reads it: no scheme for https, the port when there is one.
    static func address(_ url: URL) -> String {
        guard let host = url.host() else { return url.absoluteString }
        let scheme = url.scheme == "https" ? "" : "\(url.scheme ?? "")://"
        let port = url.port.map { ":\($0)" } ?? ""
        let path = url.path() == "/" ? "" : url.path()
        return scheme + host + port + path
    }
}

/// "This phone", behind its row on "Your Marcel".
struct ThisPhoneScreen: View {
    var settings: PhoneSettings
    var phone: PairedBackend?
    var back: () -> Void
    var widget: () -> Void
    var disconnect: () -> Void
    @Environment(\.colorScheme) private var scheme
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        ScrollView {
            ThisPhoneContent(settings: settings, phone: phone, back: back, widget: widget, disconnect: disconnect)
                .padding(ConnectionMetrics.inset)
        }
        .background(Neutral.background(scheme).color.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
        .task { await settings.refresh() }
        // Back from iOS's settings, where notifications are turned on or off.
        .onChange(of: scenePhase) { _, now in if now == .active { Task { await settings.refresh() } } }
    }
}

/// What "This phone" draws, without the scroll view around it (the snapshot tests draw this).
struct ThisPhoneContent: View {
    @Bindable var settings: PhoneSettings
    var phone: PairedBackend?
    var back: () -> Void
    var widget: () -> Void
    var disconnect: () -> Void

    @State private var confirming = false
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            ScreenHeader(title: String(localized: "This phone", bundle: .module), back: back)
            RowCard(items: ThisPhoneRow.rows(notifications: settings.notifications, phone: phone)) { row in
                switch row.id {
                case .notifications: ValueRow(title: row.title, value: row.value, action: settings.openNotifications)
                case .faceID: FaceIDRow(title: row.title, isOn: $settings.faceID)
                case .island: FaceIDRow(title: row.title, isOn: $settings.island)
                case .widget: ValueRow(title: row.title, value: row.value, action: widget)
                case .homeServer, .disconnect: ValueRow(title: row.title, value: row.value, action: nil)
                }
            }
            RowCard(items: [ThisPhoneRow(id: .disconnect, title: String(localized: "Disconnect this phone", bundle: .module), value: "")]) { row in
                Button { confirming = true } label: {
                    Text(row.title)
                        .foregroundStyle(Neutral.text(scheme).color)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 8)
                        .frame(minHeight: PixelMetrics.minTapTarget + 8)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
        .confirmationDialog(String(localized: "Disconnect this phone?", bundle: .module), isPresented: $confirming, titleVisibility: .visible) {
            Button(String(localized: "Disconnect", bundle: .module), role: .destructive, action: disconnect)
        } message: {
            Text("To connect it again you need a new link from the person who runs Marcel at home.", bundle: .module)
        }
    }
}

/// A switch row in the member's button colour: Face ID, and Marcel in the Dynamic Island.
private struct FaceIDRow: View {
    var title: String
    @Binding var isOn: Bool
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        Toggle(isOn: $isOn) {
            Text(title).foregroundStyle(Neutral.text(scheme).color)
        }
        .toggleStyle(MemberSwitch())
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .frame(minHeight: PixelMetrics.minTapTarget + 8)
        .accessibilityValue(isOn ? String(localized: "On", bundle: .module) : String(localized: "Off", bundle: .module))
    }
}

/// A switch drawn here rather than by UIKit: the member's button colour when on, and the snapshot tests can draw it.
private struct MemberSwitch: ToggleStyle {
    func makeBody(configuration: Configuration) -> some View {
        Switch(configuration: configuration)
    }

    private struct Switch: View {
        var configuration: Configuration
        @Environment(\.colorScheme) private var scheme
        @Environment(\.memberLook) private var look

        var body: some View {
            Button { configuration.isOn.toggle() } label: {
                HStack(spacing: 12) {
                    configuration.label
                    Spacer(minLength: 0)
                    Capsule()
                        .fill(configuration.isOn ? look.button.color : Neutral.quiet(scheme).color.opacity(0.35))
                        .frame(width: 51, height: 31)
                        .overlay(alignment: configuration.isOn ? .trailing : .leading) {
                            Circle().fill(Color.white).padding(2).shadow(radius: 1, y: 1)
                        }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .animation(.snappy(duration: 0.2), value: configuration.isOn)
        }
    }
}
