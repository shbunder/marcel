import Foundation

/// A card Marcel showed under its reply, described in A2UI (MAR-227). marcel-agent checked it against the A2UI version
/// it pins and sends it as an AG-UI activity `a2ui_card`, with the `show` tool's result; it stays in the conversation the
/// same way.
///
/// Only A2UI's basic parts are drawn: text, image, row, column, list and button. So a card never has a field to type
/// in. A button only puts its words in the member's message field: it never sends anything by itself. A card the app
/// cannot read in full is shown as its words alone (`text`).
public struct A2UICard: Codable, Equatable, Hashable, Sendable {
    /// One part of the card, with its parts inside.
    public indirect enum Part: Codable, Equatable, Hashable, Sendable {
        public enum TextStyle: String, Codable, Sendable {
            case title, heading, subheading, body, caption
        }

        case text(String, style: TextStyle)
        case image(URL)
        case row([Part])
        case column([Part])
        case list([Part], horizontal: Bool)
        /// `words`: what it says. `fills`: what it puts in the message field.
        case button(words: String, fills: String)
    }

    /// The card drawn as parts; nil when the app cannot read it in full.
    public var root: Part?
    /// The card's words, a line each: what is shown, and read, when `root` is nil.
    public var text: String

    public init(root: Part?, text: String) {
        self.root = root
        self.text = text
    }

    /// The A2UI version cards are described in, as marcel-agent pins it.
    public static let version = "1.0"

    /// The id of the component at the top of a card, as A2UI names it.
    static let root = "root"

    /// The kind of AG-UI activity it comes as.
    static let activity = "a2ui_card"

    /// From the activity's content, as JSON. Nil when it holds neither parts the app can draw nor words.
    init?(content: Data) {
        guard let wire = try? JSONDecoder().decode(Wire.self, from: content) else { return nil }
        self.init(wire: wire)
    }

    init?(wire: Wire) {
        var builder = Builder(wire.components ?? [])
        let root = wire.version == Self.version ? builder.part(Self.root) : nil
        let text = wire.text ?? ""
        guard root != nil || !text.isEmpty else { return nil }
        self.init(root: root, text: text)
    }

    /// The activity's content as marcel-agent writes it: A2UI's components, the one with the id `root` at the top.
    struct Wire: Decodable {
        struct Action: Decodable {
            struct Event: Decodable {
                var name: String
                var userMessage: String?
            }

            var event: Event?
        }

        /// One component, with every property any of the basic parts has. A value that is no plain string, such as
        /// a binding to data, fails it, and so leaves the card to its words.
        struct Component: Decodable {
            var id: String
            var component: String
            var text: String?
            var url: String?
            var variant: String?
            var children: [String]?
            var direction: String?
            var child: String?
            var action: Action?
        }

        var version: String?
        var components: [Component]?
        var text: String?

        private enum CodingKeys: CodingKey { case version, components, text }

        /// Components the app cannot read leave the card to its words, which are read all the same.
        init(from decoder: any Decoder) throws {
            let values = try decoder.container(keyedBy: CodingKeys.self)
            version = try? values.decodeIfPresent(String.self, forKey: .version)
            components = try? values.decodeIfPresent([Component].self, forKey: .components)
            text = try? values.decodeIfPresent(String.self, forKey: .text)
        }
    }

    /// Builds the parts from the root down. Each component has one place; one used twice, missing, of a kind the app
    /// does not draw, or too deep, leaves the whole card to its words.
    private struct Builder {
        static let deepest = 8
        let components: [String: Wire.Component]
        var used: Set<String> = []

        init(_ list: [Wire.Component]) {
            var components: [String: Wire.Component] = [:]
            for component in list {
                // Two of one id: neither is drawn.
                components[component.id] = components[component.id] == nil ? component : nil
            }
            self.components = components
        }

        mutating func part(_ id: String, depth: Int = 1) -> Part? {
            guard depth <= Self.deepest, !used.contains(id), let component = components[id] else { return nil }
            used.insert(id)
            switch component.component {
            case "Text": // not shown: an A2UI component's name
                guard let text = component.text else { return nil }
                return .text(text, style: Self.style(component.variant))
            case "Image": // not shown: an A2UI component's name
                guard let address = component.url, address.hasPrefix("https://"), let url = URL(string: address)
                else { return nil }
                return .image(url)
            case "Row", "Column", "List": // not shown: A2UI components' names
                guard let ids = component.children else { return nil }
                var parts: [Part] = []
                for child in ids {
                    guard let part = part(child, depth: depth + 1) else { return nil }
                    parts.append(part)
                }
                if component.component == "Row" { return .row(parts) } // not shown: an A2UI component's name
                if component.component == "Column" { return .column(parts) } // not shown: an A2UI component's name
                return .list(parts, horizontal: component.direction == "horizontal")
            case "Button": // not shown: an A2UI component's name
                guard let child = component.child, let event = component.action?.event,
                      case .text(let words, _) = part(child, depth: depth + 1) else { return nil }
                let fills = event.userMessage.flatMap { $0.isEmpty ? nil : $0 } ?? words
                return .button(words: words, fills: fills)
            default:
                return nil
            }
        }

        static func style(_ variant: String?) -> Part.TextStyle {
            switch variant {
            case "h1", "h2": .title
            case "h3": .heading
            case "h4", "h5": .subheading
            case "caption": .caption
            default: .body
            }
        }
    }
}
