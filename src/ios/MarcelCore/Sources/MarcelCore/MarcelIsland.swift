import Foundation
#if canImport(ActivityKit) && os(iOS)
import ActivityKit
#endif

/// Marcel in the Dynamic Island and on the lock screen (MAR-372): Apple's Live Activity. The app starts it while it is
/// open; marcel-agent changes it by push while the app is closed (`island.py`), so the name of this type, and the keys of
/// `ContentState`, are what marcel-agent sends (`ATTRIBUTES_TYPE`, `Shown`). Nothing about the activity is fixed: what
/// it shows is all in its state, so a new name or avatar shows at the next change.
public struct MarcelIsland: Codable, Hashable, Sendable {
    public init() {}

    /// What the island shows: the assistant's name and avatar, and what Marcel does. Never what a question is about:
    /// anyone near the phone can read the lock screen.
    public struct ContentState: Codable, Hashable, Sendable {
        public var name: String
        /// The avatar's short code; nil until one is picked.
        public var avatar: String?
        public var doing: Doing

        public init(name: String, avatar: String? = nil, doing: Doing = .free) {
            self.name = name
            self.avatar = avatar
            self.doing = doing
        }
    }

    /// What Marcel does, as design/around-the-avatar has it: one thing at a time.
    public enum Doing: String, Codable, Hashable, Sendable, CaseIterable {
        /// Nothing goes on: the island is a way to reach Marcel.
        case free
        /// A turn runs longer than a moment.
        case working
        /// "?": Marcel asks something (whether to go on) and waits for the answer.
        case asks
        /// "!": Marcel needs the member's yes, or the phone.
        case needs

        /// A word a newer marcel-agent sends that this version does not know shows as free, never as an error.
        public init(from decoder: any Decoder) throws {
            self = Doing(rawValue: try decoder.singleValueContainer().decode(String.self)) ?? .free
        }

        /// What the app itself sees: a reply arriving is work; an open question waits for the member.
        public static func seen(answering: Bool, waitsForAnAnswer: Bool) -> Doing {
            if answering { return .working }
            return waitsForAnAnswer ? .needs : .free
        }

        /// The orange sign beside the animal: "?" or "!", or none.
        public var sign: String? {
            switch self {
            case .asks: "?"
            case .needs: "!"
            case .free, .working: nil
            }
        }
    }
}

extension MarcelIsland {
    /// Where a tap on the island opens the app: ready to type when nothing goes on, at the conversation otherwise,
    /// where the work or the question is.
    public static func link(_ doing: Doing, edition: AppEdition = .current) -> URL {
        edition.link(doing == .free ? askLinkHost : "conversation")
    }

    /// `marcel://ask`: the conversation with the keyboard up.
    public static let askLinkHost = "ask"
}

#if canImport(ActivityKit) && os(iOS)
extension MarcelIsland: ActivityAttributes {}
#endif
