import AvatarKit
import Foundation
import MarcelCore
import Observation

/// The one conversation, as the screen shows it. Your message shows the moment you send it; Marcel's reply grows as
/// its pieces arrive from the transport. One reply at a time: while one is arriving you can type the next message,
/// but not send it (the backend refuses a second message while Marcel is still answering).
@MainActor
@Observable
public final class ChatModel {
    /// What Marcel is doing, for the avatar and the top bar.
    public enum Activity: Equatable, Sendable {
        case idle
        /// Your message is sent; nothing of the reply has arrived yet.
        case thinking
        /// The reply is arriving.
        case talking
    }

    public private(set) var messages: [ChatMessage]
    /// What is in the text field.
    public var draft = ""
    public private(set) var activity: Activity = .idle
    /// Why the last reply did not arrive in full, in plain words.
    public private(set) var problem: String?

    @ObservationIgnored private let transport: any ChatTransport

    public init(transport: any ChatTransport, messages: [ChatMessage] = []) {
        self.transport = transport
        self.messages = messages
    }

    private var text: String { draft.trimmingCharacters(in: .whitespacesAndNewlines) }

    public var canSend: Bool { activity == .idle && !text.isEmpty }

    /// Sends what is in the field. Your message shows at once; the task it returns ends when Marcel's reply is
    /// complete. Returns nil, and does nothing, when the field is empty or a reply is still arriving.
    @discardableResult
    public func send() -> Task<Void, Never>? {
        guard canSend else { return nil }
        let text = text
        draft = ""
        problem = nil
        messages.append(ChatMessage(author: .member, text: text))
        activity = .thinking
        return Task { await receive(transport.send(text)) }
    }

    private func receive(_ reply: AsyncThrowingStream<String, Error>) async {
        // The reply's row is added with its first piece, so an empty reply never shows.
        var row: Int?
        do {
            for try await piece in reply {
                if let row {
                    messages[row].text += piece
                } else {
                    messages.append(ChatMessage(author: .marcel, text: piece, isArriving: true))
                    row = messages.count - 1
                    activity = .talking
                }
            }
        } catch {
            problem = "Marcel could not finish the reply. Send your message again."
        }
        if let row { messages[row].isArriving = false }
        activity = .idle
    }
}

extension ChatModel.Activity {
    /// The avatar's pose. The giraffe has no talking loop: it types on its laptop while the reply is written.
    public var avatar: AvatarState {
        switch self {
        case .idle: .idle
        case .thinking: .thinking
        case .talking: .working(1)
        }
    }

    /// The few words under Marcel's name, or nil when there is nothing to say.
    public var caption: String? {
        switch self {
        case .idle: nil
        case .thinking: "Thinking…"
        case .talking: "Writing…"
        }
    }

    /// What VoiceOver reads for the top bar.
    public func spoken(name: String) -> String {
        switch self {
        case .idle: name
        case .thinking: "\(name) is thinking"
        case .talking: "\(name) is writing"
        }
    }
}
