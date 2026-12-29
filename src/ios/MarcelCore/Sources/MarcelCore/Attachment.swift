import Foundation

/// A photo or a file the member sends with a message (MAR-242): taken with the camera, chosen from Photos or Files, or
/// a scanned document.
///
/// - While it is on this phone to be sent, it holds its bytes (`data`). Once the backend has it, the conversation gives
///   it by its address in the member's inbox (`address`), and its bytes are fetched from there to show it.
/// - The backend takes JPEG, PNG, GIF and WebP photos and PDF files, each at most 5 MB, at most 5 in one message. The
///   app checks the same before sending, so the member hears it at once.
public struct Attachment: Identifiable, Codable, Equatable, Sendable {
    public let id: String
    /// What it is: `image/jpeg`, `application/pdf`.
    public var mediaType: String
    /// The bytes, while it is on this phone to be sent. Nil for one the backend gave by its address.
    public var data: Data?
    /// Where the backend keeps it, such as `/files/inbox/<name>.jpg`. Nil until it does.
    public var address: String?
    /// What the member sees it called: the file's name, or "Scan". Nil for a photo, and for one the backend gave.
    public var name: String?

    public init(id: String = UUID().uuidString, mediaType: String, data: Data? = nil, address: String? = nil,
                name: String? = nil) {
        self.id = id
        self.mediaType = mediaType
        self.data = data
        self.address = address
        self.name = name
    }

    /// The kinds the backend takes, by media type.
    public static let kinds: Set<String> = ["image/jpeg", "image/png", "image/gif", "image/webp", "application/pdf"]
    /// The most bytes one may have.
    public static let largest = 5 * 1024 * 1024
    /// The most one message may carry.
    public static let most = 5

    /// Said when one is larger than the backend takes, in the backend's own words.
    public static var tooLarge: String {
        String(localized: "This file is larger than 5 MB, so Marcel cannot take it. Send a smaller one.", bundle: .module)
    }
    /// Said when one is of a kind the backend does not take, in the backend's own words.
    public static var unknownKind: String {
        String(localized: "Marcel takes photos (JPEG, PNG, GIF or WebP) and PDF files. This one is another kind, so it was not sent.",
               bundle: .module)
    }
    /// Said when a message would carry more than the backend takes.
    public static var tooMany: String {
        String(localized: "A message can carry at most 5 photos or files. Send the rest in another one.", bundle: .module)
    }

    /// A photo, shown as a picture; anything else is a file, shown by its name.
    public var isPhoto: Bool { mediaType.hasPrefix("image/") }

    /// What VoiceOver and the file's tile call it.
    public var title: String {
        if let name, !name.isEmpty { return name }
        return isPhoto ? String(localized: "Photo", bundle: .module) : String(localized: "PDF document", bundle: .module)
    }

    /// Why the backend would refuse it, in its own words; nil when it takes it.
    public var refusal: String? {
        guard Self.kinds.contains(mediaType) else { return Self.unknownKind }
        if let data, data.count > Self.largest { return Self.tooLarge }
        return nil
    }

    /// The part of the AG-UI message that carries it: an image or a document, with its bytes.
    var part: [String: Any] {
        let source: [String: Any] = ["type": "data", "value": (data ?? Data()).base64EncodedString(),
                                     "mimeType": mediaType]
        return ["type": isPhoto ? "image" : "document", "source": source]
    }

    /// One read from a part of the member's message as the backend gives it: a photo or file by its address, or with
    /// its bytes. Nil for words, or a part of another kind.
    init?(part: [String: Any], id: String) {
        guard let type = part["type"] as? String, type == "image" || type == "document",
              let source = part["source"] as? [String: Any], let value = source["value"] as? String
        else { return nil }
        let mediaType = source["mimeType"] as? String ?? (type == "image" ? "image/jpeg" : "application/pdf")
        switch source["type"] as? String {
        case "url": self.init(id: id, mediaType: mediaType, address: value)
        case "data": self.init(id: id, mediaType: mediaType, data: Data(base64Encoded: value))
        default: return nil
        }
    }
}

/// The words and the photos and files of a member's message, from its AG-UI `content`: a string, or a list of parts.
struct MemberContent {
    var text = ""
    var attachments: [Attachment] = []

    init(_ content: Any?, messageId: String) {
        if let text = content as? String {
            self.text = text
            return
        }
        guard let parts = content as? [[String: Any]] else { return }
        text = parts.compactMap { $0["type"] as? String == "text" ? $0["text"] as? String : nil }.joined(separator: " ")
        attachments = parts.enumerated().compactMap { at, part in Attachment(part: part, id: "\(messageId).\(at)") }
    }

    /// The `content` the backend is sent for words and attachments: the words alone as a string, as before; with
    /// attachments a list of parts, the words first.
    static func sent(_ text: String, _ attachments: [Attachment]) -> Any {
        guard !attachments.isEmpty else { return text }
        let words: [[String: Any]] = text.isEmpty ? [] : [["type": "text", "text": text]]
        return words + attachments.map(\.part)
    }
}
