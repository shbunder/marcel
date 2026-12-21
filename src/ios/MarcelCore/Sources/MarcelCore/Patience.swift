/// What `work` gives, or `fallback` once `limit` has passed or nobody listens any more, whichever comes first. The
/// wait then ends at once: `work` is told to stop, and not waited for. A task group would wait for it, and iOS can
/// hold a call up for as long as one of its own services does not respond (MAR-119).
public func waiting<Answer: Sendable>(atMost limit: Duration, otherwise fallback: Answer,
                                      for work: @escaping @Sendable () async -> Answer) async -> Answer {
    let (answers, give) = AsyncStream<Answer>.makeStream()
    let working = Task { give.yield(await work()) }
    let timer = Task {
        try? await Task.sleep(for: limit)
        give.yield(fallback)
    }
    defer {
        working.cancel()
        timer.cancel()
    }
    for await answer in answers { return answer }
    return fallback
}
