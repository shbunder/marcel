import Foundation

/// One of the member's connections, as the family's connection service describes it (`GET /connections`, relayed by
/// marcel-agent; the shape is in src/kit/README.md, "The connection screens"). The app has no code for any one
/// connection: every screen is drawn from this.
///
/// Read tolerantly, so a newer service never breaks the app: a state, a sign-in kind or a field's `per` this version
/// does not know is kept as `.unknown` and the connection is marked not understood (`isUnderstood`); a missing
/// optional part gets a plain default.
public struct Connection: Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var description: String
    /// Who the connection is for (`for`): everyone, adults, owner or children-with-permission. Not used by the screens.
    public var audience: String
    /// An Apple SF Symbol name; nil when the service gives none.
    public var icon: String?
    public var state: State
    /// When and why the member's sign-in stopped working. Only for `stopped`.
    public var stopped: Stop?
    /// What it does without asking, and what it asks first for.
    public var reads: [Tool]
    public var writes: [Tool]
    public var signIn: SignIn
    /// The member's own lists, such as the calendars they subscribe to by link (KIT-12). Empty for most connections.
    public var lists: [EntryList]
    /// Whether the member keeps their sites under this connection: the browser's (MAR-359). False when not said.
    public var sites: Bool

    public init(id: String, name: String, description: String = "", audience: String = "", icon: String? = nil,
                state: State, stopped: Stop? = nil, reads: [Tool] = [], writes: [Tool] = [], signIn: SignIn,
                lists: [EntryList] = [], sites: Bool = false) {
        self.id = id
        self.name = name
        self.description = description
        self.audience = audience
        self.icon = icon
        self.state = state
        self.stopped = stopped
        self.reads = reads
        self.writes = writes
        self.signIn = signIn
        self.lists = lists
        self.sites = sites
    }

    public enum State: Hashable, Sendable {
        case on, off, stopped, waitingForOwner, ownerOnly, notForChildren
        case unknown(String)

        public init(_ raw: String) {
            switch raw {
            case "on": self = .on
            case "off": self = .off
            case "stopped": self = .stopped
            case "waiting-for-owner": self = .waitingForOwner
            case "owner-only": self = .ownerOnly
            case "not-for-children": self = .notForChildren
            default: self = .unknown(raw)
            }
        }
    }

    public struct Stop: Equatable, Sendable {
        /// Nil when the service's time could not be read.
        public var at: Date?
        public var reason: String

        public init(at: Date?, reason: String) {
            self.at = at
            self.reason = reason
        }
    }

    /// A tool, by the sentence the member reads ("I read your calendar").
    public struct Tool: Equatable, Sendable {
        public var tool: String
        public var summary: String

        public init(tool: String, summary: String) {
            self.tool = tool
            self.summary = summary
        }
    }

    public struct SignIn: Equatable, Sendable {
        public var kind: Kind
        /// The form's fields; empty for any other kind.
        public var fields: [Field]

        public init(kind: Kind, fields: [Field] = []) {
            self.kind = kind
            self.fields = fields
        }

        public enum Kind: Hashable, Sendable {
            case none, form, oauth
            case unknown(String)

            public init(_ raw: String) {
                switch raw {
                case "none": self = .none
                case "form": self = .form
                case "oauth": self = .oauth
                default: self = .unknown(raw)
                }
            }
        }
    }

    /// One field of a sign-in form.
    public struct Field: Equatable, Sendable, Identifiable {
        public var name: String
        public var label: String
        public var help: String
        /// Greyed text the empty field shows.
        public var example: String?
        /// A page on how to get one. https only.
        public var link: URL?
        /// Shown as dots; its value never comes back.
        public var secret: Bool
        public var per: Per

        public var id: String { name }

        public init(name: String, label: String, help: String = "", example: String? = nil, link: URL? = nil,
                    secret: Bool = false, per: Per = .member) {
            self.name = name
            self.label = label
            self.help = help
            self.example = example
            self.link = link
            self.secret = secret
            self.per = per
        }

        /// Whose value it is: the member's own, or one for the whole family that only the owner gives.
        public enum Per: Hashable, Sendable {
            case member, family
            case unknown(String)

            public init(_ raw: String) {
                switch raw {
                case "member": self = .member
                case "family": self = .family
                default: self = .unknown(raw)
                }
            }
        }
    }

    /// A list of named entries the member keeps after connecting: each entry a name and a value ("Work", a calendar's
    /// link). No one else sees or changes them (src/kit/README.md, "Lists").
    public struct EntryList: Equatable, Sendable, Identifiable {
        public var id: String
        /// "Calendars".
        public var label: String
        public var help: String
        /// What each entry's value is: "Link", with its help line.
        public var value: Value
        /// In the order they were added.
        public var entries: [Entry]

        public init(id: String, label: String, help: String = "", value: Value, entries: [Entry] = []) {
            self.id = id
            self.label = label
            self.help = help
            self.value = value
            self.entries = entries
        }

        /// What an entry's value is, described as a form's field is.
        public struct Value: Equatable, Sendable {
            public var label: String
            public var help: String
            public var example: String?
            /// A page on how to get one. https only.
            public var link: URL?
            /// Kept locked at home: an entry's value never comes back.
            public var secret: Bool

            public init(label: String, help: String = "", example: String? = nil, link: URL? = nil,
                        secret: Bool = false) {
                self.label = label
                self.help = help
                self.example = example
                self.link = link
                self.secret = secret
            }
        }

        public struct Entry: Equatable, Sendable, Identifiable {
            public var id: String
            public var name: String
            /// Nil when the list is secret.
            public var value: String?

            public init(id: String, name: String, value: String? = nil) {
                self.id = id
                self.name = name
                self.value = value
            }
        }
    }

    /// Whether this version of the app knows everything it needs to show and switch on this connection. When not,
    /// the screens show it greyed, and say this version cannot switch it on yet.
    public var isUnderstood: Bool {
        if case .unknown = state { return false }
        if case .unknown = signIn.kind { return false }
        return !signIn.fields.contains { if case .unknown = $0.per { true } else { false } }
    }
}

// MARK: Reading the answers

extension Connection {
    /// The connections of a `GET /connections` answer, in the order given. An entry without an id is left out;
    /// an answer without a `connections` list is an error.
    public static func list(from data: Data) throws -> [Connection] {
        struct Answer: Decodable { var connections: [Lenient] }
        return try JSONDecoder().decode(Answer.self, from: data).connections.compactMap(\.connection)
    }

    /// The `connection` of a sign-in or switch-off answer.
    public static func one(from data: Data) throws -> Connection {
        struct Answer: Decodable { var connection: Lenient }
        guard let connection = try JSONDecoder().decode(Answer.self, from: data).connection.connection else {
            // not shown: for the log
            throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "a connection without an id"))
        }
        return connection
    }

    /// One entry, or nil when it cannot be a connection at all (no id, not an object).
    private struct Lenient: Decodable {
        var connection: Connection?

        init(from decoder: Decoder) throws {
            connection = try? Connection(reading: decoder)
        }
    }

    private enum Key: String, CodingKey {
        case id, name, description, icon, state, stopped, reads, writes, signIn, kind, fields, at, reason, tool,
             summary, label, help, example, link, secret, per, lists, value, entries, sites
        case audience = "for"
    }

    private init(reading decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Key.self)
        let id = try c.decode(String.self, forKey: .id)
        self.init(
            id: id,
            name: c.text(.name) ?? id,
            description: c.text(.description) ?? "",
            audience: c.text(.audience) ?? "",
            icon: c.text(.icon),
            state: State(c.text(.state) ?? ""),
            stopped: Self.stop(c),
            reads: Self.tools(c, .reads),
            writes: Self.tools(c, .writes),
            signIn: Self.signIn(c),
            lists: Self.lists(c),
            sites: ((try? c.decodeIfPresent(Bool.self, forKey: .sites)) ?? nil) ?? false)
    }

    /// The lists, each one that has an id; an entry without an id is left out.
    private static func lists(_ c: KeyedDecodingContainer<Key>) -> [EntryList] {
        objects(c, .lists).compactMap { l in
            guard let id = l.text(.id) else { return nil }
            let v = try? l.nestedContainer(keyedBy: Key.self, forKey: .value)
            let value = EntryList.Value(label: v?.text(.label) ?? String(localized: "Value", bundle: .module), help: v?.text(.help) ?? "",
                                        example: v?.text(.example), link: v.flatMap(httpsLink),
                                        secret: v.map(isSecret) ?? false)
            let entries = objects(l, .entries).compactMap { e in
                e.text(.id).map { EntryList.Entry(id: $0, name: e.text(.name) ?? $0, value: e.text(.value)) }
            }
            return EntryList(id: id, label: l.text(.label) ?? id, help: l.text(.help) ?? "", value: value,
                             entries: entries)
        }
    }

    /// The objects of a list at `key`, stepping over anything that is not one.
    private static func objects(_ c: KeyedDecodingContainer<Key>, _ key: Key) -> [KeyedDecodingContainer<Key>] {
        guard var list = try? c.nestedUnkeyedContainer(forKey: key) else { return [] }
        var objects: [KeyedDecodingContainer<Key>] = []
        while !list.isAtEnd {
            if let object = try? list.nestedContainer(keyedBy: Key.self) {
                objects.append(object)
            } else {
                _ = try? list.decode(Skip.self)
            }
        }
        return objects
    }

    /// A secret flag that cannot be read counts as secret: dots never do harm, plain text might.
    private static func isSecret(_ f: KeyedDecodingContainer<Key>) -> Bool {
        f.contains(.secret) && (try? f.decodeNil(forKey: .secret)) != true
            ? ((try? f.decode(Bool.self, forKey: .secret)) ?? true)
            : false
    }

    private static func httpsLink(_ f: KeyedDecodingContainer<Key>) -> URL? {
        f.text(.link).flatMap(URL.init(string:)).flatMap { $0.scheme == "https" && $0.host() != nil ? $0 : nil }
    }

    private static func stop(_ c: KeyedDecodingContainer<Key>) -> Stop? {
        guard let s = try? c.nestedContainer(keyedBy: Key.self, forKey: .stopped) else { return nil }
        return Stop(at: s.text(.at).flatMap(time), reason: s.text(.reason) ?? "")
    }

    /// An ISO 8601 time, with or without fractions of a second.
    static func time(_ text: String) -> Date? {
        (try? Date(text, strategy: .iso8601))
            ?? (try? Date(text, strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true)))
    }

    private static func tools(_ c: KeyedDecodingContainer<Key>, _ key: Key) -> [Tool] {
        guard var list = try? c.nestedUnkeyedContainer(forKey: key) else { return [] }
        var tools: [Tool] = []
        while !list.isAtEnd {
            guard let t = try? list.nestedContainer(keyedBy: Key.self) else {
                _ = try? list.decode(Skip.self)
                continue
            }
            let tool = t.text(.tool) ?? ""
            tools.append(Tool(tool: tool, summary: t.text(.summary) ?? tool))
        }
        return tools
    }

    private static func signIn(_ c: KeyedDecodingContainer<Key>) -> SignIn {
        guard let s = try? c.nestedContainer(keyedBy: Key.self, forKey: .signIn) else { return SignIn(kind: .unknown("")) }
        let kind = SignIn.Kind(s.text(.kind) ?? "")
        guard kind == .form, var list = try? s.nestedUnkeyedContainer(forKey: .fields) else { return SignIn(kind: kind) }
        var fields: [Field] = []
        while !list.isAtEnd {
            guard let f = try? list.nestedContainer(keyedBy: Key.self), let name = f.text(.name) else {
                _ = try? list.decode(Skip.self)
                continue
            }
            fields.append(field(f, name: name))
        }
        return SignIn(kind: kind, fields: fields)
    }

    private static func field(_ f: KeyedDecodingContainer<Key>, name: String) -> Field {
        Field(name: name, label: f.text(.label) ?? name, help: f.text(.help) ?? "", example: f.text(.example),
              link: httpsLink(f), secret: isSecret(f), per: Field.Per(f.text(.per) ?? "member"))
    }

    /// Anything, to step over an entry that cannot be read.
    private struct Skip: Decodable {
        init(from decoder: Decoder) throws {}
    }
}

private extension KeyedDecodingContainer {
    /// The text at `key`, or nil when it is missing, null or not text.
    func text(_ key: Key) -> String? {
        (try? decodeIfPresent(String.self, forKey: key)) ?? nil
    }
}
