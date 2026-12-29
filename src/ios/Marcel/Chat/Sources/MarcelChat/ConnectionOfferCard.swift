import MarcelCore
import PixelKit
import SwiftUI

/// What the card of a connection Marcel offered says (MAR-8), from the offer and the member's connections as they are
/// now. It holds nothing to fill in: "Connect" opens the app's own sign-in for the connection, the same screens as
/// Connections behind the avatar, so the card itself never asks for a password. Once the connection is on, the card
/// says so and has no button.
public struct OfferCard: Equatable, Sendable {
    public var title: String
    public var line: String
    /// The button's word; nil when there is nothing to do here.
    public var button: String?
    /// Where the button goes: the sign-in form itself where the connection has one, else the connection's own page.
    var route: ConnectionRoute?
    public var isOn: Bool

    /// `connection`: the offered connection in the member's list; nil while the list is not loaded, or when the
    /// connection is gone from it.
    public init(_ offer: ConnectionOffer, connection: Connection?, assistant: String) {
        let name = connection?.name ?? offer.name
        let id = offer.connection
        title = String(localized: "Connect \(name)", bundle: .module)
        line = String(localized: "You sign in in the app itself. \(assistant) never sees your password.", bundle: .module)
        button = String(localized: "Connect", bundle: .module)
        route = .connection(id)
        isOn = false
        guard let connection, connection.isUnderstood else { return }
        switch connection.state {
        case .on:
            (title, line, button, route, isOn) = (String(localized: "\(name) is on", bundle: .module),
                                                  String(localized: "\(assistant) can use it from now on.", bundle: .module),
                                                  nil, nil, true)
        case .off where connection.signIn.kind == .form:
            route = .form(id)
        case .stopped:
            (title, button) = (String(localized: "Sign in to \(name) again", bundle: .module),
                               String(localized: "Sign in again", bundle: .module))
            route = connection.signIn.kind == .form ? .form(id) : .connection(id)
        case .ownerOnly, .notForChildren:
            // The server offers only a connection the member can have; this one changed since.
            (line, button, route) = (String(localized: "You cannot switch it on yourself.", bundle: .module), nil, nil)
        default:
            break
        }
    }
}

/// The card under Marcel's reply: a small label, the connection's name in what it asks, the line on signing in, and
/// "Connect", or once the connection is on, a tick and "<name> is on". Drawn natively, like the card that asks for a
/// yes (MAR-10).
struct ConnectionOfferCard: View {
    var card: OfferCard
    var look: MemberLook
    /// Opens the sign-in; nil where the app has no connection screens.
    var connect: (() -> Void)?

    @Environment(\.colorScheme) private var scheme

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            PixelText(card.isOn ? String(localized: "Connected", bundle: .module) : String(localized: "Connection", bundle: .module),
                      role: .smallLabel)
                .foregroundStyle(Neutral.quiet(scheme).color)
                .accessibilityHidden(true)
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                if card.isOn {
                    Image(systemName: "checkmark").accessibilityHidden(true)
                }
                Text(card.title)
                    .font(.body.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(Neutral.text(scheme).color)
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            Text(card.line)
                .font(.subheadline)
                .foregroundStyle(Neutral.quiet(scheme).color)
                .fixedSize(horizontal: false, vertical: true)
            if let button = card.button, let connect {
                Button(action: connect) {
                    Text(button)
                        .font(.body.weight(.bold))
                        .foregroundStyle(look.buttonText.color)
                        .padding(.horizontal, 22)
                        .frame(minHeight: PixelMetrics.minTapTarget)
                        .background(look.button.color, in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityHint(String(localized: "Opens the sign-in in the app", bundle: .module))
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Neutral.background(scheme).color, in: RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(edge, lineWidth: card.isOn ? 1 : 2))
        .accessibilityElement(children: .contain)
    }

    private var edge: Color {
        card.isOn ? Neutral.quiet(scheme).color.opacity(0.4) : look.button.color
    }
}
