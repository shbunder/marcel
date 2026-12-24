import Foundation

/// The member's own assistant, as the backend names it (ADR-018): the name the member gave it, and its tone. The app
/// uses the name wherever it speaks of the member's own assistant ("Message Juno…"). "Marcel" stays the name of the
/// app and of the family's home server.
public struct Assistant: Codable, Equatable, Sendable {
    public var name: String
    /// `plain`, `warm` or `playful`.
    public var tone: String
    /// The short code of the avatar the member picked (`giraffe-00k8-0jeq`); nil until they pick one.
    public var avatar: String?

    public init(name: String, tone: String = "plain", avatar: String? = nil) {
        self.name = name
        self.tone = tone
        self.avatar = avatar
    }

    /// Every member's assistant until they name it, and what an older backend that does not say stands for.
    public static let marcel = Assistant(name: "Marcel") // not shown: a name, never translated

    /// The `assistant` of a backend answer (`POST /pair`, `GET /conversation`), or nil when the answer has none or
    /// it cannot be read: an older backend, which the app treats as Marcel.
    public static func read(from data: Data) -> Assistant? {
        struct Answer: Decodable {
            struct Said: Decodable {
                var name: String
                var tone: String?
                var avatar: String?
            }

            var assistant: Said?
        }
        // An assistant the app cannot read is treated as none: it must never stop pairing or loading.
        guard let said = (try? JSONDecoder().decode(Answer.self, from: data))?.assistant, !said.name.isEmpty else {
            return nil
        }
        return Assistant(name: said.name, tone: said.tone ?? "plain", avatar: said.avatar)
    }
}
