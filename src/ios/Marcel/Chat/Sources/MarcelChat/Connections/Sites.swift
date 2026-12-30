import Foundation
import MarcelCore
import Observation

/// "Sites Marcel signs in to" (MAR-359): the member's kept sites, on the page of the connection that says `sites`.
///
/// A password is typed only in the app. It is handed to the request and taken out of every field before the request
/// is on its way: nothing of it stays in a model, a setting, the Keychain or a log.
@MainActor
@Observable
public final class SitesModel {
    public enum Phase: Equatable, Sendable {
        /// Before the first answer: nothing shows, so a child never sees the section appear.
        case loading
        case loaded
        /// The list could not be loaded: the sentence, with "Try again".
        case failed(String)
        /// Sites are for adults only: the section is not shown at all.
        case notForYou
    }

    public private(set) var phase: Phase = .loading
    public private(set) var sites: [Site] = []
    /// The site a request is on its way for.
    public private(set) var busy: String?
    /// Why the last request for a site did not go through, by the site's id.
    public private(set) var problems: [String: String] = [:]

    @ObservationIgnored let client: any SitesClient
    @ObservationIgnored weak var connections: ConnectionsModel?
    @ObservationIgnored let calendar: Calendar

    init(client: any SitesClient, calendar: Calendar) {
        self.client = client
        self.calendar = calendar
    }

    var assistantName: String { connections?.assistantName ?? Assistant.marcel.name }

    public var title: String {
        assistantName == Assistant.marcel.name
            ? String(localized: "Sites Marcel signs in to", bundle: .module)
            : String(localized: "Sites \(assistantName) signs in to", bundle: .module)
    }

    public var emptySentence: String {
        String(localized: "No sites yet. Add one where you keep a user name and password, such as a shop's.",
               bundle: .module)
    }

    public var addTitle: String { String(localized: "Add a site", bundle: .module) }

    public func load() async {
        do {
            sites = try await client.sites()
            phase = .loaded
        } catch {
            fail(error) { phase = .failed($0) }
        }
    }

    /// Puts the list an answer has in place of the one shown.
    func show(_ list: [Site]) {
        sites = list
        phase = .loaded
    }

    /// The password of a kept site, typed again. `take` hands it over and empties the field it came from.
    @discardableResult
    public func typeAgain(_ id: String, take: () -> String) async -> Bool {
        let password = take()
        guard !password.isEmpty else { return false }
        return await run(id) { try await $0.password(site: id, password: password) }
    }

    @discardableResult
    public func code(_ id: String, take: () -> String) async -> Bool {
        let code = take().trimmingCharacters(in: .whitespacesAndNewlines)
        guard !code.isEmpty else { return false }
        return await run(id) { try await $0.code(site: id, code: code) }
    }

    @discardableResult
    public func forget(_ id: String) async -> Bool {
        busy = id
        problems[id] = nil
        defer { busy = nil }
        do {
            show(try await client.forget(site: id))
            return true
        } catch {
            fail(error) { problems[id] = $0 }
            return false
        }
    }

    private func run(_ id: String, _ work: (any SitesClient) async throws -> Site) async -> Bool {
        busy = id
        problems[id] = nil
        defer { busy = nil }
        do {
            let site = try await work(client)
            if let at = sites.firstIndex(where: { $0.id == site.id }) { sites[at] = site } else { sites.append(site) }
            return true
        } catch {
            fail(error) { problems[id] = $0 }
            return false
        }
    }

    func fail(_ error: Error, _ say: (String) -> Void) {
        switch error as? SitesError {
        case .signedOut?: connections?.signOut()
        case .adultsOnly?: phase = .notForYou
        case let known?: say(known.sentence)
        case nil: say(SitesError.unexpected(0).sentence)
        }
    }

    // MARK: One row

    /// What a kept site's row shows.
    public struct Row: Equatable, Sendable, Identifiable {
        public enum Asks: Equatable, Sendable {
            case nothing
            case password
            case code
        }

        public var id: String
        public var name: String
        public var userName: String
        /// The grey line about its state; nil when it is ready.
        public var state: String?
        /// Whether the state needs the member: in the amber colour.
        public var needsYou: Bool
        public var asks: Asks
    }

    public var rows: [Row] { sites.map(row) }

    func row(_ site: Site) -> Row {
        let name = site.name
        switch site.state {
        case .ready, .unknown:
            return Row(id: site.id, name: name, userName: site.userName, state: nil, needsYou: false, asks: .nothing)
        case .typeAgain:
            return Row(id: site.id, name: name, userName: site.userName,
                       state: String(localized: "The password did not work. Type it again.", bundle: .module),
                       needsYou: true, asks: .password)
        case .wait:
            let until = site.waitUntil.map(time)
            return Row(id: site.id, name: name, userName: site.userName,
                       state: until.map { String(localized: "No new password until \($0).", bundle: .module) }
                           ?? String(localized: "No new password for now.", bundle: .module),
                       needsYou: true, asks: .nothing)
        case .passwordOnAPage:
            return Row(id: site.id, name: name, userName: site.userName,
                       state: String(localized: "Your password stands on a page of \(name). If the site shows it, change it there, then type it again.",
                                     bundle: .module),
                       needsYou: true, asks: .password)
        case .code:
            return Row(id: site.id, name: name, userName: site.userName,
                       state: String(localized: "\(name) asks for a code.", bundle: .module),
                       needsYou: true, asks: .code)
        }
    }

    /// "29 December 14:30", in the phone's time zone and the app's language.
    private func time(_ date: Date) -> String {
        let format = DateFormatter()
        format.locale = AppLanguage.locale
        format.calendar = calendar
        format.timeZone = calendar.timeZone
        format.dateFormat = "d MMMM HH:mm"
        return format.string(from: date)
    }

    public func forgetQuestion(_ row: Row) -> String {
        String(localized: "Forget \(row.name)?", bundle: .module)
    }

    public func forgetNote(_ row: Row) -> String {
        String(localized: "\(assistantName) forgets the password and the session. You stay signed in at \(row.name) until you sign out there, with its own \"sign out everywhere\".",
               bundle: .module)
    }

    /// A fresh set-up for adding a site.
    public func setUp() -> SiteSetUp { SiteSetUp(model: self) }
}

/// Adding one site (MAR-359): the address, the name the password will be used at, the user name and password, a code
/// when the site asks, and "Are you signed in here?".
@MainActor
@Observable
public final class SiteSetUp {
    public enum Step: Equatable, Sendable {
        case address
        /// Is this the name the password will be used at? `first` shows the words about what signing in gives.
        case name(SiteName, picture: Data?, first: Bool)
        case signIn(SiteName)
        case code
        case signedIn(picture: Data?)
        /// It is over: kept, or not.
        case finished(kept: Bool)
    }

    public private(set) var step: Step = .address
    public var address = ""
    public var userName = ""
    /// Emptied the moment it is sent.
    public var password = ""
    public var code = ""
    public private(set) var isSending = false
    /// The amber box: why the last step did not go through.
    public private(set) var warning: String?
    /// The address asked for is the sign-in page's own.
    public private(set) var asksSignInPage = false

    @ObservationIgnored private weak var model: SitesModel?
    @ObservationIgnored private var setUpID: String?
    /// The site's name, from the first name asked about.
    @ObservationIgnored private var site = ""

    init(model: SitesModel) {
        self.model = model
    }

    private var assistant: String { model?.assistantName ?? Assistant.marcel.name }

    // MARK: Words

    public var title: String {
        switch step {
        case .address, .name, .signedIn, .finished: String(localized: "Add a site", bundle: .module)
        case .signIn(let name): String(localized: "Your sign-in at \(name.shownName)", bundle: .module)
        case .code: String(localized: "A code from \(site)", bundle: .module)
        }
    }

    /// Above the name in the header of the sign-in step; the name has a line of its own, so it is never broken.
    public var signInAt: String { String(localized: "Your sign-in at", bundle: .module) }

    public var addressIntro: String {
        String(localized: "\(assistant) signs in there by itself with your user name and password, and only looks: it sends nothing and buys nothing.",
               bundle: .module)
    }

    public var addressLabel: String {
        asksSignInPage ? String(localized: "Address of the sign-in page", bundle: .module)
                       : String(localized: "Address of the site", bundle: .module)
    }

    public var lookTitle: String { String(localized: "Look", bundle: .module) }
    public var lookingLine: String {
        String(localized: "Opening the site at home. This can take a moment.", bundle: .module)
    }

    /// The first name: "Your password will be used only at"; another: "also at".
    public func question(first: Bool) -> String {
        first ? String(localized: "Your password will be used only at", bundle: .module)
              : String(localized: "Your password will also be used at", bundle: .module)
    }

    public var isThatRight: String { String(localized: "Is that right?", bundle: .module) }

    public var foreignWarning: String {
        String(localized: "This name has letters outside the plain alphabet. It may imitate the name of another site.",
               bundle: .module)
    }

    public var goodToKnow: String { String(localized: "Good to know", bundle: .module) }

    /// Said once, the same for every site: what signing in gives. It informs; it asks nothing.
    public var whatSigningInGives: [String] {
        [String(localized: "What \(assistant) sees on the pages once signed in goes to the maker of its AI, as a message does.",
                bundle: .module),
         String(localized: "A mailbox, or an account that opens other accounts, gives \(assistant) access to more than this one site.",
                bundle: .module),
         String(localized: "Use a password you use nowhere else.", bundle: .module),
         String(localized: "Whoever runs your family's Marcel at home can technically read kept passwords.", bundle: .module),
         String(localized: "The site may mail you about a new sign-in.", bundle: .module)]
    }

    public var yes: String { String(localized: "Yes", bundle: .module) }
    public var no: String { String(localized: "No", bundle: .module) }

    public var userNameLabel: String { String(localized: "User name", bundle: .module) }
    public var passwordLabel: String { String(localized: "Password", bundle: .module) }
    public var lock: String {
        String(localized: "Your password goes straight to your family's Marcel at home and is kept locked there. The AI never sees it.",
               bundle: .module)
    }
    public var signInTitle: String { String(localized: "Sign in", bundle: .module) }

    public var codeLine: String {
        String(localized: "\(site) asks for a code: the one it sent you by mail or text message, or the one in your app.",
               bundle: .module)
    }
    public var codeLabel: String { String(localized: "Code", bundle: .module) }
    public var sendTitle: String { String(localized: "Send", bundle: .module) }

    public var signedInQuestion: String { String(localized: "Are you signed in here?", bundle: .module) }
    public var signedInHelp: String {
        String(localized: "This is the page \(assistant) sees after signing in. Say yes only if it shows you signed in.",
               bundle: .module)
    }

    public var finishedTitle: String {
        step == .finished(kept: true) ? String(localized: "\(assistant) can sign in at \(site)", bundle: .module)
                                      : String(localized: "\(site) was not kept", bundle: .module)
    }
    public var finishedLine: String {
        step == .finished(kept: true)
            ? String(localized: "Ask, for example, \"Where is my parcel?\"", bundle: .module)
            : String(localized: "Its password and session were forgotten at home.", bundle: .module)
    }
    public var doneTitle: String { String(localized: "Done", bundle: .module) }

    // MARK: Can it go on

    public var canLook: Bool { !isSending && !Self.trim(address).isEmpty }
    public var canSignIn: Bool { !isSending && !Self.trim(userName).isEmpty && !password.isEmpty }
    public var canSendCode: Bool { !isSending && !Self.trim(code).isEmpty }

    private static func trim(_ text: String) -> String { text.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// The address as typed, with https:// before it when no scheme was typed.
    static func address(_ typed: String) -> String {
        let text = trim(typed)
        return text.contains("://") ? text : "https://" + text
    }

    // MARK: The steps

    public func look() async {
        guard canLook, let model else { return }
        let typed = Self.address(self.address)
        await send { [self] in
            if let earlier = setUpID { _ = try? await model.client.cancel(earlier) }
            setUpID = nil
            let look = try await model.client.look(typed)
            setUpID = look.setUp
            site = Self.siteName(typed) ?? look.name.shownName
            asksSignInPage = false
            step = .name(look.name, picture: look.picture, first: true)
        }
    }

    /// Yes to the name asked about.
    public func yesToName() async {
        guard case .name(let name, _, let first) = step else { return }
        if first {
            warning = nil
            step = .signIn(name)
            return
        }
        guard let model, let setUpID else { return }
        await send { [self] in go(try await model.client.confirm(setUpID, name: name.name)) }
    }

    /// Signs in with what was typed. The password leaves the field before the request goes.
    public func signIn() async {
        guard canSignIn, case .signIn(let name) = step, let model, let setUpID else { return }
        let typed = password
        password = ""
        let user = Self.trim(userName)
        await send { [self] in
            go(try await model.client.signIn(setUpID, name: name.name, userName: user, password: typed))
        }
    }

    public func sendCode() async {
        guard canSendCode, let model, let setUpID else { return }
        let typed = Self.trim(code)
        code = ""
        await send { [self] in go(try await model.client.code(setUpID, code: typed)) }
    }

    /// The answer to "Are you signed in here?". Only yes keeps the site.
    public func signedIn(_ yes: Bool) async {
        guard case .signedIn = step, let model, let setUpID else { return }
        await send { [self] in
            model.show(try await model.client.done(setUpID, signedIn: yes))
            self.setUpID = nil
            step = .finished(kept: yes)
        }
    }

    /// No to a name, or leaving the screen: the set-up at home is closed, and what was typed goes.
    public func cancel() async {
        password = ""
        code = ""
        guard let model, let setUpID else { return }
        self.setUpID = nil
        if let list = try? await model.client.cancel(setUpID) { model.show(list) }
    }

    /// No to a name: closed, and back to the address.
    public func noToName() async {
        await cancel()
        warning = nil
        step = .address
    }

    private func go(_ next: SiteStep) {
        switch next {
        case .signedIn(let picture): step = .signedIn(picture: picture)
        case .code: step = .code
        case .name(let name): step = .name(name, picture: nil, first: false)
        }
    }

    private func send(_ work: () async throws -> Void) async {
        isSending = true
        warning = nil
        defer { isSending = false }
        do {
            try await work()
        } catch let error as SitesError {
            refused(error)
        } catch {
            warning = SitesError.unexpected(0).sentence
        }
    }

    private func refused(_ error: SitesError) {
        password = ""
        switch error {
        case .signedOut, .adultsOnly:
            model?.fail(error) { _ in }
            warning = error == .adultsOnly ? error.sentence : nil
            setUpID = nil
            step = .address
            return
        default:
            warning = error.sentence
        }
        switch error.why {
        case "no-sign-in-page":
            asksSignInPage = true
            address = ""
            step = .address
        case "too-late", "name-changed":
            setUpID = nil
            step = .address
        default:
            break
        }
    }

    /// "shop.test" for "https://www.shop.test/login".
    static func siteName(_ address: String) -> String? {
        guard let host = URLComponents(string: address)?.host, !host.isEmpty else { return nil }
        return host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
    }
}
