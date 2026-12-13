import Foundation

/// How a message reaches Marcel and how the reply comes back. The chat knows only this; what is behind it (today a
/// stand-in, later the backend) can change without the chat noticing.
public protocol ChatTransport: Sendable {
    /// Sends the member's text. Marcel's reply comes back as pieces of text, in order, so it can be shown as it is
    /// written. The stream ends when the reply is complete, and throws when it could not be finished.
    func send(_ text: String) -> AsyncThrowingStream<String, Error>
}

/// A stand-in for the backend: answers every message with the same canned text, word by word, with no network.
public struct CannedTransport: ChatTransport {
    /// How long before the first piece, so "thinking" can be seen.
    public var thinking: Duration
    /// How long between two pieces.
    public var between: Duration
    /// The whole reply to a message.
    public var reply: @Sendable (String) -> String

    public init(thinking: Duration = .seconds(1), between: Duration = .milliseconds(60),
                reply: @escaping @Sendable (String) -> String = CannedTransport.standInReply) {
        self.thinking = thinking
        self.between = between
        self.reply = reply
    }

    /// Says plainly that nothing real is answering, so a canned reply is never mistaken for Marcel's.
    public static let standInReply: @Sendable (String) -> String = { said in
        "Hello! I am **not connected** to your family's Marcel yet, so this is a canned reply.\n\n"
            + "You said: “\(said)”"
    }

    public func send(_ text: String) -> AsyncThrowingStream<String, Error> {
        let pieces = Self.pieces(of: reply(text))
        let thinking = thinking, between = between
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    try await Task.sleep(for: thinking)
                    for (index, piece) in pieces.enumerated() {
                        if index > 0 { try await Task.sleep(for: between) }
                        continuation.yield(piece)
                    }
                    continuation.finish()
                } catch {
                    // Nobody is listening any more.
                    continuation.finish()
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    /// The reply cut after each run of spaces or line breaks, so the pieces add up to the reply exactly.
    static func pieces(of reply: String) -> [String] {
        var pieces: [String] = []
        var piece = ""
        for character in reply {
            if !character.isWhitespace, piece.last?.isWhitespace == true {
                pieces.append(piece)
                piece = ""
            }
            piece.append(character)
        }
        if !piece.isEmpty { pieces.append(piece) }
        return pieces
    }
}
