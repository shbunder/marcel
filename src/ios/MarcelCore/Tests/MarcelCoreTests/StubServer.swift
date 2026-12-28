import Foundation

/// A pretend backend behind a URLSession: each test says how it answers each request, and sees every request made.
/// It plugs in as a `URLProtocol`, so the code under test uses URLSession exactly as it does against the network.
final class StubServer: @unchecked Sendable {
    /// One answer: a status, the body in pieces, and whether the connection breaks after the last piece.
    struct Answer {
        var status: Int = 200
        var pieces: [Data] = []
        var breaks = false
        /// No answer at all: the connection fails before any status arrives.
        var unreachable = false
        /// Headers besides `Content-Type: text/event-stream`, which they can replace.
        var headers: [String: String] = [:]

        static func status(_ status: Int, _ body: String = "") -> Answer {
            Answer(status: status, pieces: body.isEmpty ? [] : [Data(body.utf8)])
        }

        static func stream(_ text: String, breaks: Bool = false) -> Answer {
            // One piece per line, so a reader sees the stream arrive bit by bit.
            let lines = text.components(separatedBy: "\n").map { Data(($0 + "\n").utf8) }
            return Answer(status: 200, pieces: lines, breaks: breaks)
        }

        static let offline = Answer(unreachable: true)

        /// The error page of the tunnel in front of the home server (Cloudflare's), for a marcel-agent it cannot reach.
        static func tunnel(_ status: Int) -> Answer {
            Answer(status: status, pieces: [Data("<!DOCTYPE html><title>error code: \(status)</title>".utf8)],
                   headers: ["Content-Type": "text/html; charset=UTF-8", "Server": "cloudflare"])
        }

        /// An answer of marcel-agent itself, which is JSON.
        static func json(_ status: Int, _ body: String) -> Answer {
            Answer(status: status, pieces: [Data(body.utf8)], headers: ["Content-Type": "application/json"])
        }
    }

    struct Request {
        var method: String
        var host: String?
        var path: String
        /// The path as sent, percent-encoding kept.
        var rawPath: String = ""
        var query: String?
        var headers: [String: String]
        var body: Data?

        var json: [String: Any]? {
            body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
        }
    }

    private static let lock = NSLock()
    // Guarded by `lock`.
    nonisolated(unsafe) private static var servers: [String: StubServer] = [:]

    let id = UUID().uuidString
    let session: URLSession
    private let lock = NSLock()
    private var routes: [String: (Request) -> Answer] = [:]
    private var seen: [Request] = []

    init() {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubProtocol.self]
        configuration.httpAdditionalHeaders = ["X-Stub-Server": id]
        session = URLSession(configuration: configuration)
        Self.lock.withLock { Self.servers[id] = self }
    }

    deinit {
        Self.lock.withLock { Self.servers[id] = nil }
    }

    /// How "POST /agent" (and so on) is answered, one answer after the other; the last one repeats.
    func on(_ route: String, _ answers: Answer...) {
        var left = answers
        on(route) { _ in left.count > 1 ? left.removeFirst() : left[0] }
    }

    func on(_ route: String, answer: @escaping (Request) -> Answer) {
        lock.withLock { routes[route] = answer }
    }

    var requests: [Request] { lock.withLock { seen } }

    fileprivate func answer(_ request: Request) -> Answer {
        let route = lock.withLock {
            seen.append(request)
            return routes["\(request.method) \(request.path)"]
        }
        // Outside the lock: a route may look at the requests seen so far.
        return route?(request) ?? .status(599, "no route")
    }

    fileprivate static func server(for request: URLRequest) -> StubServer? {
        guard let id = request.value(forHTTPHeaderField: "X-Stub-Server") else { return nil }
        return lock.withLock { servers[id] }
    }
}

final class StubProtocol: URLProtocol, @unchecked Sendable {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}

    override func startLoading() {
        guard let server = StubServer.server(for: request), let url = request.url else {
            client?.urlProtocol(self, didFailWithError: URLError(.cannotConnectToHost))
            return
        }
        let seen = StubServer.Request(
            method: request.httpMethod ?? "GET", host: url.host(), path: url.path,
            rawPath: url.path(percentEncoded: true), query: url.query,
            headers: request.allHTTPHeaderFields ?? [:], body: request.httpBody ?? Self.read(request.httpBodyStream))
        let answer = server.answer(seen)
        if answer.unreachable {
            client?.urlProtocol(self, didFailWithError: URLError(.cannotConnectToHost))
            return
        }
        let response = HTTPURLResponse(url: url, statusCode: answer.status, httpVersion: "HTTP/1.1",
                                       headerFields: ["Content-Type": "text/event-stream"].merging(answer.headers) { $1 })!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        for piece in answer.pieces { client?.urlProtocol(self, didLoad: piece) }
        if answer.breaks {
            // A moment after the last piece, as on a real network; at the same instant the break overtakes the text.
            let client = client
            DispatchQueue.global().asyncAfter(deadline: .now() + 0.1) {
                client?.urlProtocol(self, didFailWithError: URLError(.networkConnectionLost))
            }
        } else {
            client?.urlProtocolDidFinishLoading(self)
        }
    }

    private static func read(_ stream: InputStream?) -> Data? {
        guard let stream else { return nil }
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 4096)
        while stream.hasBytesAvailable {
            let count = stream.read(&buffer, maxLength: buffer.count)
            guard count > 0 else { break }
            data.append(buffer, count: count)
        }
        return data
    }
}
