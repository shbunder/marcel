import Contacts
import MarcelCore

/// Finds people in the member's contacts with iOS when Marcel asks (MAR-231): every account on the phone at once. Only
/// the people the name matches are read and given (`ContactsPage`), never the address book; nothing is changed or kept.
/// The first time, iOS asks the member's permission with the sentence in the app's settings
/// (`NSContactsUsageDescription`).
struct PhoneContacts: PhoneAnswering {
    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        guard let asked = ContactsQuestion(arguments: question.arguments) else {
            // not shown: words for the model
            return .wrongQuestion("name is the name, or a part of it, of the person to find, as Anna.")
        }
        guard (try? await CNContactStore().requestAccess(for: .contacts)) == true else {
            // not shown: words for the model
            return .notAllowed(to: "their contacts")
        }
        // iOS reads the contacts while the caller waits; not on the main thread.
        let found = await Task.detached { Self.contacts(named: asked.name) }.value
        return .contacts(ContactsPage(asked, contacts: found))
    }

    private static var keys: [any CNKeyDescriptor] { [
        CNContactFormatter.descriptorForRequiredKeys(for: .fullName),
        CNContactNicknameKey as NSString, CNContactOrganizationNameKey as NSString,
        CNContactPhoneNumbersKey as NSString, CNContactEmailAddressesKey as NSString,
        CNContactBirthdayKey as NSString, CNContactPostalAddressesKey as NSString,
    ] }

    private static func contacts(named name: String) -> [PhoneContact] {
        let matching = CNContact.predicateForContacts(matchingName: name)
        let found = (try? CNContactStore().unifiedContacts(matching: matching, keysToFetch: keys)) ?? []
        return found.map { contact in
            PhoneContact(
                name: CNContactFormatter.string(from: contact, style: .fullName) ?? contact.organizationName,
                nickname: contact.nickname, organization: contact.organizationName,
                phones: contact.phoneNumbers.map { Labelled(label($0.label), $0.value.stringValue) },
                mails: contact.emailAddresses.map { Labelled(label($0.label), $0.value as String) },
                birthday: contact.birthday,
                addresses: contact.postalAddresses.map { address in
                    let lines = CNPostalAddressFormatter.string(from: address.value, style: .mailingAddress)
                    return Labelled(label(address.label), lines.split(separator: "\n").joined(separator: ", "))
                })
        }
    }

    private static func label(_ label: String?) -> String {
        label.map { CNLabeledValue<NSString>.localizedString(forLabel: $0) } ?? ""
    }
}
