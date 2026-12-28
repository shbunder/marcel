import Foundation

/// The conversation through the phone's copy of it (MAR-141, ADR-026): what the backend gives is kept, and what is kept
/// is shown without asking the backend.
///
/// - `held` is what the app opens on, before the backend answered.
/// - `conversation` asks for the newest page, and for what left the conversation when something changed. Then it fetches
///   the older pages, one after another, until the phone has the very first message.
/// - `earlier` reads the copy, and asks the backend only for what is not in it yet. Its cursor is the id of the first
///   message shown.
/// - A turn goes to the backend as it is. Once it is over, the copy takes in what it added.
public actor KeepingTransport: ChatTransport {
    /// How many pages are fetched at most to join what is new to what was shown, before the newest page is shown alone.
    static let mostPagesToJoin = 10
    /// The cursor for "before everything the copy has not": the whole newest page waits for the phone.
    private static let end = "the-end"

    private let server: any ConversationServer
    private let file: ConversationCopyFile
    private let pageSize: Int
    private let opened: Conversation?
    private var copy: ConversationCopy?
    private var forgotten = false
    /// The older page being fetched now, so scrolling up and filling never ask for the same one twice.
    private var growing: Task<Void, Error>?
    private var filling: Task<Void, Never>?
    private var catchingUp: Task<Void, Never>?

    public init(_ server: any ConversationServer, copy file: ConversationCopyFile,
                pageSize: Int = BackendTransport.shownMessages) {
        self.server = server
        self.file = file
        self.pageSize = pageSize
        let copy = file.load()
        self.copy = copy
        opened = copy.map { Self.page(of: $0.newest, upTo: $0.newest.messages.count, size: pageSize) }
    }

    public nonisolated func held() -> Conversation? { opened }

    public nonisolated func forget() {
        file.forget()
        Task { await stop() }
    }

    private func stop() {
        (forgotten, copy) = (true, nil)
        for task in [filling, catchingUp] { task?.cancel() }
        growing?.cancel()
    }

    // MARK: Loading

    public func conversation() async throws -> Conversation {
        var page = try await server.conversation()
        var before = copy
        if let known = copy?.latest, known != page.latest {
            before = try await withoutChanges(after: known)
        }
        guard !forgotten else { throw CancellationError() }
        // A message that waits for the phone's answer is one the phone still has to send: it is kept there (MAR-98).
        let waiting = [page.waiting?.asked, page.waiting?.row].compactMap(\.self)
        let stretch = ConversationCopy.Stretch(messages: page.messages.filter { !waiting.contains($0.id) }, older: page.older)
        let lastShown = before?.newest.messages.last?.id
        if before == nil {
            copy = ConversationCopy(newest: stretch, latest: page.latest)
        } else {
            before?.take(newest: stretch, latest: page.latest)
            copy = before
        }
        save()
        for _ in 0..<Self.mostPagesToJoin where copy?.rest != nil {
            do { try await grow() } catch { break }
        }
        guard let now = copy?.newest else { throw CancellationError() }
        // More came in than one page: from the last message that was shown, so what is shown joins up with it.
        let first = now.index(of: stretch.messages.first?.id) ?? now.messages.count
        let start = min(first, now.index(of: lastShown) ?? first)
        page.messages = now.messages[start..<first] + page.messages
        page.older = Self.cursor(in: now, at: start)
        fill()
        return page
    }

    /// The copy without what left the conversation since `known`. When that cannot be asked, the copy is dropped and
    /// filled again from the newest page, so what did arrive is shown meanwhile (MAR-298). Not when the phone is
    /// signed out, its Keychain could not be read, or the load was let go of: then the load fails as it is.
    private func withoutChanges(after known: ConversationMark) async throws -> ConversationCopy? {
        do {
            return copy?.without(try await server.changes(after: known))
        } catch {
            if Task.isCancelled || error is CancellationError || (error as? URLError)?.code == .cancelled
                || [.signedOut, .tokenUnreadable].contains(error as? TransportError) { throw error }
            return nil
        }
    }

    public func earlier(before cursor: String) async throws -> Conversation {
        while let now = copy?.newest {
            let at = cursor == Self.end ? now.messages.count : now.index(of: cursor)
            if let at, at > 0 || now.older == nil { return Self.page(of: now, upTo: at, size: pageSize) }
            guard now.older != nil else { break }
            try await grow()
        }
        return Conversation(messages: [], running: false)
    }

    private static func page(of stretch: ConversationCopy.Stretch, upTo end: Int, size: Int) -> Conversation {
        let start = max(0, end - size)
        return Conversation(messages: Array(stretch.messages[start..<end]), running: false,
                            older: cursor(in: stretch, at: start))
    }

    /// The cursor for what is before the message at `index`. Nil when that is the very first one.
    private static func cursor(in stretch: ConversationCopy.Stretch, at index: Int) -> String? {
        guard index > 0 || stretch.older != nil else { return nil }
        return index < stretch.messages.count ? stretch.messages[index].id : end
    }

    // MARK: Filling

    /// Adds the page before what the copy holds.
    private func grow() async throws {
        if let growing { return try await growing.value }
        let task = Task { try await addAPage() }
        growing = task
        defer { growing = nil }
        try await task.value
    }

    private func addAPage() async throws {
        guard let cursor = copy?.newest.older else { return }
        let page = try await server.earlier(before: cursor)
        // Changed meanwhile: this page may not belong before it any more.
        guard copy?.newest.older == cursor else { return }
        copy?.take(older: .init(messages: page.messages, older: page.older))
        save()
    }

    /// Fetches everything the copy misses. One that breaks off goes on at the next load.
    private func fill() {
        guard filling == nil else { return }
        filling = Task {
            while copy?.newest.older != nil, !Task.isCancelled {
                do { try await grow() } catch { break }
            }
            filling = nil
        }
    }

    private func save() {
        if let copy { file.save(copy) }
    }

    /// Ends when nothing older is being fetched any more.
    func filled() async { await filling?.value }

    /// Ends when what the last turn added is in the copy.
    func settled() async {
        await catchingUp?.value
        await filled()
    }

    // MARK: A turn

    public nonisolated func send(_ text: String, attachments: [Attachment], id: String, earlier: [String])
        -> AsyncThrowingStream<TurnUpdate, Error> {
        let turn = server.send(text, attachments: attachments, id: id, earlier: earlier)
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    for try await update in turn { continuation.yield(update) }
                    // Let go of before its end: the app is going away, and loads when it comes back.
                    if !Task.isCancelled { await catchUp() }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    /// Takes in what a turn added, without holding up the chat. When it fails, the next load does it.
    private func catchUp() {
        catchingUp = Task { _ = try? await conversation() }
    }

    public nonisolated func follow() -> AsyncThrowingStream<TurnUpdate, Error> { server.follow() }

    /// The answer goes to the backend as it is. Once its turn is over, the copy takes in what it added.
    public nonisolated func answer(_ question: String, yes: Bool) -> AsyncThrowingStream<TurnUpdate, Error> {
        let answered = server.answer(question, yes: yes)
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    for try await update in answered { continuation.yield(update) }
                    if !Task.isCancelled { await catchUp() }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }
    /// The backend's live stream as it is: what it tells is loaded through `conversation`, which keeps it.
    public nonisolated func liveChanges() -> AsyncThrowingStream<Int, Error>? { server.liveChanges() }
    public func has(_ ids: [String]) async throws -> Set<String> { try await server.has(ids) }
    public func attachment(at address: String) async throws -> Data { try await server.attachment(at: address) }
    public func seen(_ runId: String) async { await server.seen(runId) }
    public func stopTurn() async { await server.stopTurn() }
}
