import AvatarKit
import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The conversation, Your Marcel, This phone and the connection screens on a phone set to Dutch (MAR-250): nothing on them
/// is English from the app's catalogs, and every large-text check of `LargeTextTests` holds in Dutch too.
///
/// Run in Dutch by `make -C src/ios test-dutch` (the runner is told `MARCEL_LANGUAGE=nl`); in the English run they skip.
/// Texts that come from the server or a connection (a connection's name, its fields, a refusal) are data, not the app's.
@MainActor
final class InDutchTests: LargeTextTests {
    override func setUp() async throws {
        try await super.setUp()
        try XCTSkipUnless(Locale.preferredLanguages.first?.hasPrefix("nl") == true, "runs in Dutch only: make test-dutch")
    }

    // MARK: What counts as English

    /// The app's English texts that have another Dutch: MarcelChat's own and those of the packages that draw on its
    /// screens, each as a pattern in which a value (%@, %lld) stands for any words.
    private static let english: [(key: String, pattern: NSRegularExpression)] = {
        let own = AppLanguage.bundle
        let beside = own.bundleURL.deletingLastPathComponent()
        let bundles = [own] + ["MarcelCore_MarcelCore", "PixelKit_PixelKit", "AvatarKit_AvatarKit"].compactMap {
            Bundle(url: beside.appendingPathComponent("\($0).bundle"))
        }
        var found: [(String, NSRegularExpression)] = []
        for bundle in bundles {
            guard let path = bundle.path(forResource: "Localizable", ofType: "strings", inDirectory: nil,
                                         forLocalization: "nl"),
                  let dutch = NSDictionary(contentsOfFile: path) as? [String: String] else { continue }
            for (key, value) in dutch where value != key {
                let words = key.replacingOccurrences(of: #"%(\d+\$)?(@|lld|ld|d)"#, with: "", options: .regularExpression)
                guard words.range(of: #"[A-Za-z]{2,}"#, options: .regularExpression) != nil else { continue }
                let pattern = NSRegularExpression.escapedPattern(for: key)
                    .replacingOccurrences(of: #"%(\d+\\\$)?(@|lld|ld|d)"#, with: ".+", options: .regularExpression)
                if let regex = try? NSRegularExpression(pattern: "^\(pattern)$") { found.append((key, regex)) }
            }
        }
        return found
    }()

    /// The English text `text` is, or one of its parts separated by a comma, if any.
    private func englishIn(_ text: String) -> String? {
        let parts = [text] + text.components(separatedBy: ", ")
        for part in parts where !part.isEmpty {
            let range = NSRange(part.startIndex..., in: part)
            if let hit = Self.english.first(where: { $0.pattern.firstMatch(in: part, range: range) != nil }) {
                return "\(part) (English: \(hit.key))"
            }
        }
        return nil
    }

    private func assertDutch(_ texts: [String], _ screen: String, file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertFalse(texts.isEmpty, "\(screen): nothing was read", file: file, line: line)
        for text in texts {
            if let english = englishIn(text) {
                XCTFail("\(screen): \(english)", file: file, line: line)
            }
        }
    }

    private func read(_ view: some View) -> [String] {
        VoiceOverTree.elements(of: view).flatMap { [$0.label, $0.value, $0.hint] + $0.actions }.filter { !$0.isEmpty }
    }

    func testTheCatalogsAreReadInDutch() {
        XCTAssertFalse(Self.english.isEmpty, "no Dutch catalog was found")
        XCTAssertEqual(String(localized: "Try again", bundle: AppLanguage.bundle), "Opnieuw proberen")
    }

    // MARK: The conversation

    func testTheConversationsOwnWordsAreDutch() async {
        let transport = HandTransport()
        let model = ChatModel(transport: transport, assistant: Assistant(name: "Juno"))
        var texts = [model.placeholder, model.fieldLabel]
        model.draft = "Hoe laat is het?"
        let turn = model.send()
        for _ in 0..<200 where !transport.sent.contains("Hoe laat is het?") {
            try? await Task.sleep(for: .milliseconds(10))
        }
        transport.reconnecting()
        for _ in 0..<200 where model.status != .outOfReach {
            try? await Task.sleep(for: .milliseconds(10))
        }
        XCTAssertEqual(model.status, .outOfReach)
        texts.append(model.statusWord ?? "")
        texts.append(model.outOfReachLine ?? "")
        texts += read(ChatAvatarButton(name: "Juno", avatar: .thinking, word: model.statusWord) {})
        turn?.cancel()

        let calendar = Calendar.current
        let now = Date()
        texts.append(DayLine.text(for: now, now: now, calendar: calendar))
        texts.append(DayLine.text(for: now.addingTimeInterval(-86_400), now: now, calendar: calendar))
        texts += read(DayLineView(text: DayLine.text(for: now, now: now, calendar: calendar)))

        let failed = UnsentMessage(text: "Boek de tandarts", reason: "De verbinding brak af.")
        texts += read(UnsentRow(message: failed, look: .standIn, canRetry: true, retry: {}, dismiss: {}))
        texts.append(FailureLine(failed).sentence)

        let work = Work(steps: ["agenda"], started: now.addingTimeInterval(-6), finished: now)
        texts += read(MarcelReply(text: "Je hebt morgen niets.", work: work, jobLines: []))
        assertDutch(texts, "the conversation")
        XCTAssertEqual(FailureLine(failed).sentence, String(localized: "That didn't work. Your message is kept on this phone, so you can try again.", bundle: AppLanguage.bundle))
    }

    // MARK: Your Marcel and This phone

    func testYourMarcelAndThisPhoneAreDutch() {
        let phone = PairedBackend(address: URL(string: "https://marcel.example")!, pairedAt: Date())
        let settings = PhoneSettings.standIn()
        var texts = YourMarcelRow.rows(.marcel, needsYou: 2).flatMap { [$0.title, $0.value] }
            + read(YourMarcelContent(assistant: .marcel, needsYou: 1, back: {}, open: { _ in }))
        for shown: PhoneSettings.Notifications? in [.on, .off, .notAsked] {
            texts += ThisPhoneRow.rows(notifications: shown, phone: phone).flatMap { [$0.title, $0.value] }
        }
        texts += ThisPhoneRow.rows(notifications: nil, phone: nil).map(\.value)
        texts += read(ThisPhoneContent(settings: settings, phone: phone, back: {}, widget: {}, disconnect: {}))
        texts.append(ChatAvatarButton.hint)
        assertDutch(texts.filter { $0 != "Marcel" && $0 != "marcel.example" && $0 != "Face ID" }, "Your Marcel")
        XCTAssertTrue(texts.contains("Uiterlijk en naam"), "\(texts)")
        XCTAssertTrue(texts.contains("Thuisserver, marcel.example"), "\(texts)")
    }

    func testThePagesAndCreatingYourMarcelAreDutch() async {
        let model = YourMarcelModel(assistant: .marcel, client: HandAssistant()) { _ in }
        var texts = [YourMarcelModel.Page.lookAndName.title, YourMarcelModel.Page.behaviour.title]
        texts += read(ChoicePageContent(page: .lookAndName, model: model, back: {}).environment(\.fieldsDrawnStill, true))
        texts += read(ChoicePageContent(page: .behaviour, model: model, back: {}))
        let create = CreateMarcel(model: model)
        for _ in 0..<3 {
            texts += read(CreateStepContent(create: create).environment(\.fieldsDrawnStill, true))
            texts.append(create.model.trimmedName)
            await create.next()
            model.name = "Juno"
        }
        texts += Tone.allCases.flatMap { [$0.title, $0.about, $0.example, $0.spoken] }
        assertDutch(texts.filter { $0 != "Marcel" && $0 != "Juno" }, "the pages of Your Marcel")
    }

    // MARK: Side chats (SIDE-1b)

    func testTheSideChatsAreDutch() async {
        let sides = SideChatsModel(client: SideSheetTests.NoSideChats()) { _ in
            ChatModel(transport: CannedTransport(thinking: .zero, between: .zero), unsent: MemoryUnsentStore())
        }
        var texts = ChatSection.allCases.map(\.title)
        texts += read(SideChatsList(sides: sides, open: { _ in }))
        for state: SideChatsModel.NoteSend? in [nil, .sending, .sent, .failed("De verbinding brak af.")] {
            texts += read(SendToConversationLine(state: state) {})
        }
        for title in [nil, "Vakantie"] {
            texts += read(SideNoteRow(text: "Je vlucht gaat om negen uur.", reference: SideChatReference(id: "s1", title: title)) {})
        }
        assertDutch(texts, "the side chats")
        XCTAssertTrue(texts.contains("Zijgesprekken"), "\(texts)")
    }

    // MARK: The connection screens

    private func connections(_ list: [Connection]) async -> ConnectionsModel {
        let client = HandConnections()
        client.listIs(list)
        let model = ConnectionsModel(client: client, assistantName: "Juno")
        await model.load()
        return model
    }

    func testTheConnectionListIsDutch() async {
        let stopped = Sample.make("files", .stopped, stopped: .init(at: Date(), reason: "het wachtwoord werd gewijzigd"))
        let model = await connections([Sample.vault, Sample.make("mail", .on), stopped,
                                       Sample.make("media", .waitingForOwner), Sample.make("admin", .ownerOnly),
                                       Sample.make("bank", .notForChildren)])
        var texts = [model.title, model.subtitle, model.emptySentence]
        texts += model.groups.compactMap(\.label)
        texts += model.groups.flatMap(\.rows).map(\.secondLine)
        texts += read(ConnectionsListContent(model: model, back: {}, open: { _ in }))
        for row in model.groups.flatMap(\.rows) {
            texts += read(ConnectionRowView(row: row) { _ in })
        }
        assertDutch(texts, "the list")
    }

    func testEachConnectionPageIsDutch() async {
        let stopped = Sample.make("files", .stopped, stopped: .init(at: Date(), reason: "het wachtwoord werd gewijzigd"))
        let all = [Sample.vault, Sample.make("mail", .on), Sample.make("drive", .off, kind: .oauth), stopped,
                   Sample.make("media", .waitingForOwner), Sample.make("admin", .ownerOnly),
                   Sample.make("family", .off, fields: [Sample.server, Sample.key, Sample.username])]
        let model = await connections(all)
        for connection in all {
            guard let page = model.page(connection.id) else { XCTFail(connection.id); continue }
            var texts = page.buttons.map(\.title) + page.tools.map(\.how)
            texts += read(ConnectionDetailContent(page: page))
            texts += read(ConnectionButtons(page: page) { _ in })
            if page.subtitle != connection.description { texts.append(page.subtitle) }
            assertDutch(texts, connection.id)
        }
        XCTAssertTrue(model.page("files")?.subtitle.hasPrefix("Gestopt op") == true, model.page("files")?.subtitle ?? "")
    }

    func testTheFormAndWhatFollowsAreDutch() async throws {
        let family = Sample.make("family", .off, fields: [Sample.server, Sample.key, Sample.username, Sample.password])
        let model = await connections([Sample.vault, family])
        for id in ["vault", "family"] {
            let form = try XCTUnwrap(model.form(id))
            var texts = [form.title, form.lock, form.buttonTitle, form.switchedOnTitle, form.switchedOnLine]
            texts += form.sections.compactMap(\.label)
            texts += form.sections.flatMap(\.fields).compactMap(form.linkTitle)
            texts += read(SignInFormContent(form: form))
            texts += read(SignInFormButton(form: form))
            if id == "family" { texts.append(form.subtitle) }
            assertDutch(texts.filter { !$0.hasPrefix("Vault") && !$0.hasPrefix("Family") }, "the form of \(id)")
        }
    }

    // MARK: What came after (MAR-10, MAR-8, KIT-12c, APP-WIDGET, MAR-242)

    func testTheCardsTheAttachmentsAndTheWidgetHowToAreDutch() async throws {
        // The card's own words; its sentence, details and button ("Send") are the server's, in the server's language.
        var texts = read(ApprovalCard(approval: ApprovalCardSnapshotTests.mail, look: .standIn, isSending: false,
                                      answer: { _ in })).filter { !$0.hasPrefix("Send") }
        for connection in [Sample.vault, Sample.make("vault", .on), Sample.make("vault", .stopped)] {
            let card = OfferCard(ConnectionOffer(connection: "vault", name: "Vault"), connection: connection, assistant: "Juno")
            texts += [card.title, card.line] + [card.button].compactMap { $0 }
            texts += read(ConnectionOfferCard(card: card, look: .standIn) {})
        }
        texts += AttachmentSource.allCases.map(\.title) + [AttachmentMaking.unreadable]
        texts += [ChatAvatarButton.needsYouSentence(1), ChatAvatarButton.needsYouSentence(2)]
        texts += WidgetHowTo.steps + [WidgetHowTo.after(.marcel)]
        texts += read(WidgetHowToContent(assistant: .marcel, back: {}))
        texts += YourMarcelModel.avatarRows.map(\.name)
        assertDutch(texts.filter { !$0.hasPrefix("Vault") && $0 != "Marcel" }, "the cards and the widget")
    }

    /// MAR-227: a card Marcel shows. Its words and its button's words are the model's; the picture's name and the
    /// button's hint are the app's, in Dutch.
    func testACardMarcelShowsIsDutch() {
        let card = A2UICard(root: .column([
            .image(URL(string: "https://example.org/a.png")!),
            .text("Treinen naar Gent", style: .heading),
            .button(words: "Herinner me", fills: "Herinner me aan de trein van 08:12"),
        ]), text: "Treinen naar Gent")
        let found = VoiceOverTree.elements(of: ShownCard(card: card, look: .standIn, fill: { _ in }))

        XCTAssertEqual(found.first?.label, "Afbeelding")
        XCTAssertEqual(found.last?.hint, "Zet deze woorden in je bericht. Er wordt niets verstuurd.")
        assertDutch(read(ShownCard(card: card, look: .standIn, fill: { _ in })), "a card Marcel shows")
    }

    func testAConnectionsListsAreDutch() async throws {
        let model = await connections([Sample.calendars()])
        let page = try XCTUnwrap(model.listPage("ics_calendar", list: "calendars"))
        var texts = [page.groupLabel, page.addTitle] + read(EntryListContent(page: page, back: {}, open: { _ in }))
        for entry in [nil] + page.rows.map(\.id) {
            let editor = try XCTUnwrap(model.editor("ics_calendar", list: "calendars", entry: entry))
            texts += [editor.title, editor.buttonTitle, editor.removeTitle, editor.removeQuestion, editor.valueNote]
            texts += [editor.nameLabel, editor.nameExample, editor.valueShown]
        }
        let names = Set(page.rows.map(\.name))
        // The entries' names ("Work") and the list's own words are the connection's.
        let own = texts.filter { text in !names.contains { text.hasPrefix($0) } && !text.hasPrefix("Calendars") }
        assertDutch(own, "a connection's lists")
        XCTAssertEqual(page.addTitle, "Toevoegen")
    }

    func testTheSwitchOffSheetIsDutch() async throws {
        let family = Sample.make("family", .on, fields: [Sample.server, Sample.key])
        let model = await connections([Sample.make("vault", .on), family])
        for id in ["vault", "family"] {
            let sheet = try XCTUnwrap(model.switchOffSheet(id))
            let texts = [sheet.title, sheet.text] + sheet.choices.map(\.title)
                + read(SwitchOffSheetView(sheet: sheet, model: model, id: id, close: {}))
            assertDutch(texts, "switching \(id) off")
        }
    }

    /// "Sites Marcel signs in to" and every step of adding a site (MAR-359).
    func testTheSitesScreensAreDutch() async throws {
        let client = HandConnections()
        client.listIs([SampleSite.browser])
        let hand = HandSites()
        hand.listIs(SampleSite.all)
        let model = ConnectionsModel(client: client, sites: hand, assistantName: "Juno")
        await model.load()
        let sites = try XCTUnwrap(model.sites)
        await sites.load()
        var texts = [sites.title, sites.emptySentence, sites.addTitle]
        texts += sites.rows.compactMap(\.state) + sites.rows.flatMap { [sites.forgetQuestion($0), sites.forgetNote($0)] }
        texts += read(SitesSection(model: sites, add: {}, loads: false))

        let setUp = sites.setUp()
        texts += [setUp.title, setUp.addressIntro, setUp.addressLabel, setUp.lookTitle, setUp.lookingLine]
        texts += read(SiteSetUpContent(setUp: setUp)) + read(SiteSetUpButtons(setUp: setUp) {})
        setUp.address = "shop.test"
        await setUp.look()
        texts += [setUp.question(first: true), setUp.question(first: false), setUp.isThatRight, setUp.foreignWarning,
                  setUp.goodToKnow, setUp.yes, setUp.no] + setUp.whatSigningInGives
        texts += read(SiteSetUpButtons(setUp: setUp) {})
        hand.stepsAnswer(.success(.code), .success(.signedIn(picture: SamplePicture.signedIn)))
        await setUp.yesToName()
        texts += [setUp.userNameLabel, setUp.passwordLabel, setUp.lock, setUp.signInTitle]
        setUp.userName = "anna"
        setUp.password = "made-up-pw"
        await setUp.signIn()
        texts += [setUp.title, setUp.codeLine, setUp.codeLabel, setUp.sendTitle]
        setUp.code = "123456"
        await setUp.sendCode()
        texts += [setUp.signedInQuestion, setUp.signedInHelp]
        await setUp.signedIn(true)
        texts += [setUp.finishedTitle, setUp.finishedLine, setUp.doneTitle]
        for why in ["not-https", "no-sign-in-page", "weak-password", "wait", "adults-only"] {
            texts += [SitesError.words(why) ?? why]
        }
        // The sites' names and user names are the member's own.
        let own = texts.filter { !$0.hasSuffix(".test") && !$0.hasPrefix("anna") && $0 != "A-20391" }
        assertDutch(own, "the sites screens")
        XCTAssertEqual(sites.title, "Sites waar Juno inlogt")
    }
}
