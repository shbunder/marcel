/// iOS's question whether Marcel may show notifications (PUSH-1), as the conversation sees it. The app answers it with
/// iOS itself; the tests by hand. The conversation asks it after the first message Marcel answered (`ChatModel.ask`).
@MainActor
public protocol NotificationQuestion: AnyObject {
    /// Whether the member answered iOS's question before, either way.
    func answeredBefore() async -> Bool
    /// Asks iOS (it shows the question only the first time), then gives marcel-agent the address Apple reaches this
    /// phone at. Can wait as long as the question stays on screen.
    func ask() async
}
