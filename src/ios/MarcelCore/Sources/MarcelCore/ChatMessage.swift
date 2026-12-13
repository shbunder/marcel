import Foundation

/// One message in the member's conversation with Marcel.
public struct ChatMessage: Identifiable, Equatable, Sendable {
    public enum Author: Equatable, Sendable {
        /// The person holding the phone.
        case member
        case marcel
    }

    public let id: String
    public var author: Author
    public var text: String
    /// True while more of the text is still on its way.
    public var isArriving: Bool

    public init(id: String = UUID().uuidString, author: Author, text: String, isArriving: Bool = false) {
        self.id = id
        self.author = author
        self.text = text
        self.isArriving = isArriving
    }
}
