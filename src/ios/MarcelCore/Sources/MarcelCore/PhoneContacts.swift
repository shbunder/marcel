import Foundation

/// Whom Marcel asked the phone's contacts for (MAR-231): a name, or a part of one.
public struct ContactsQuestion: Equatable, Sendable {
    /// The name as Marcel gave it, without spaces around it.
    public let name: String

    /// Reads `arguments`, the tool's JSON; nil when they hold no name.
    public init?(arguments: String) {
        guard let given = try? JSONSerialization.jsonObject(with: Data(arguments.utf8)) as? [String: Any],
              let name = (given["name"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines), !name.isEmpty
        else { return nil }
        self.name = name
    }

    /// True when each word asked starts a word of one of `names`, whatever its case and accents: "anna p" finds
    /// "Anna Peeters", not "Hanna Pauwels".
    func matches(_ names: [String]) -> Bool {
        let asked = Self.words(name)
        return names.contains { name in
            let words = Self.words(name)
            return asked.allSatisfy { part in words.contains { $0.hasPrefix(part) } }
        }
    }

    private static func words(_ text: String) -> [String] {
        text.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: nil)
            .split { !$0.isLetter && !$0.isNumber }.map(String.init)
    }
}

/// One thing of a contact with the label the phone gives it: "mobile" and a number, "home" and an address.
public struct Labelled: Equatable, Sendable {
    public var label: String
    public var value: String

    public init(_ label: String, _ value: String) {
        self.label = label
        self.value = value
    }
}

/// One person from the phone's contacts. What Marcel is given of them: no notes, no photo, no relations.
public struct PhoneContact: Equatable, Sendable {
    public var name: String
    public var nickname: String?
    public var organization: String?
    public var phones: [Labelled]
    public var mails: [Labelled]
    /// The day and month, and the year when the phone knows it.
    public var birthday: DateComponents?
    /// Each address on one line: "Veldstraat 1, 9000 Gent, Belgium".
    public var addresses: [Labelled]

    public init(name: String, nickname: String? = nil, organization: String? = nil, phones: [Labelled] = [],
                mails: [Labelled] = [], birthday: DateComponents? = nil, addresses: [Labelled] = []) {
        self.name = name
        self.nickname = nickname
        self.organization = organization
        self.phones = phones
        self.mails = mails
        self.birthday = birthday
        self.addresses = addresses
    }
}

/// The phone's answer to a contacts question: only the people whose name matches it, never the address book.
public struct ContactsPage: Equatable, Sendable {
    /// The most people one answer gives. More: Marcel is told how many more, to ask by a fuller name.
    static let mostPeople = 10

    public let question: ContactsQuestion
    public let people: [PhoneContact]
    /// How many more matched than are given.
    public let more: Int

    /// Keeps the people whose name or nickname matches the question, by name. iOS's own search already narrows them;
    /// this is what makes sure nobody else ever leaves the phone.
    public init(_ question: ContactsQuestion, contacts: [PhoneContact]) {
        let matching = contacts.filter { question.matches([$0.name, $0.nickname].compactMap(\.self)) }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
        self.question = question
        people = Array(matching.prefix(Self.mostPeople))
        more = matching.count - people.count
    }

    var json: [String: Any] {
        var page: [String: Any] = ["name": question.name, "people": people.map(Self.row)]
        if more > 0 { page["more"] = more }
        return page
    }

    private static func row(_ person: PhoneContact) -> [String: Any] {
        func labelled(_ values: [Labelled], _ key: String) -> [[String: String]] {
            values.map { ["label": $0.label, key: $0.value] }
        }
        var row: [String: Any] = ["name": person.name, "phones": labelled(person.phones, "number"),
                                  "mails": labelled(person.mails, "address")]
        if let nickname = person.nickname, !nickname.isEmpty { row["nickname"] = nickname }
        if let organization = person.organization, !organization.isEmpty { row["organization"] = organization }
        if let birthday = person.birthday.flatMap(Self.day) { row["birthday"] = birthday }
        if !person.addresses.isEmpty { row["addresses"] = labelled(person.addresses, "address") }
        return row
    }

    /// `1990-04-12`, or `--04-12` when the year is not known (ISO 8601).
    private static func day(_ birthday: DateComponents) -> String? {
        guard let month = birthday.month, let day = birthday.day else { return nil }
        let monthAndDay = String(format: "%02d-%02d", month, day)
        guard let year = birthday.year, year != NSDateComponentUndefined else { return "--" + monthAndDay }
        return String(format: "%04d-", year) + monthAndDay
    }
}
