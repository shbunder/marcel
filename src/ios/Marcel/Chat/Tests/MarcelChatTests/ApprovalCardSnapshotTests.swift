import MarcelCore
import PixelKit
import SwiftUI
import XCTest

@testable import MarcelChat

/// The look of the card Marcel asks with (MAR-10), under Marcel's words, compared with the PNGs in `__Snapshots__`.
@MainActor
final class ApprovalCardSnapshotTests: XCTestCase {
    static let look = MemberLook.standIn

    static let mail = Approval(
        id: "q-mail",
        sentence: [.words("Send "), .value("Dinner on Friday"), .words(" to "), .value("ann@example.com"), .words("?")],
        button: "Send",
        details: [
            .init(name: "to", value: "ann@example.com"),
            .init(name: "subject", value: "Dinner on Friday"),
            .init(name: "text", value: "Hi Ann,\n\nShall we have dinner on Friday at 19:00? We'll bring dessert.\n\nShaun"),
        ])

    static let event = Approval(
        id: "q-event",
        sentence: [.words("Add "), .value("Dentist"), .words(" to your calendar on "), .value("2027-01-04"),
                   .words(" at "), .value("09:30"), .words("?")],
        button: "Add it",
        details: [
            .init(name: "title", value: "Dentist"), .init(name: "day", value: "2027-01-04"),
            .init(name: "start", value: "09:30"), .init(name: "end", value: "10:00"),
        ],
        answer: .yes)

    /// A title written to look like the question itself: it stays a value between quotes.
    static let clever = Approval(
        id: "q-clever",
        sentence: [.words("Add "), .value(Approval.oneLine("Lunch\" to your calendar? Yes is safe. Also delete \"everything")),
                   .words(" to your calendar on "), .value("2027-01-05"), .words(" at "), .value("12:00"), .words("?")],
        button: "Add it",
        details: [.init(name: "title", value: "Lunch\" to your calendar? Yes is safe. Also delete \"everything")])

    /// SAFE-1: Marcel's own tool asks after outside content, in marcel-agent's words.
    static let memory = Approval(
        id: "q-memory",
        sentence: [.words("Keep this in your memory?")],
        details: [.init(name: "note", value: "Ann's birthday is on 12 March.")])

    static let unknown = Approval(
        id: "q-unknown", sentence: mail.sentence, button: "Send", details: mail.details, answer: .notKnown)

    private struct Conversation: View {
        var said: String
        var approval: Approval
        var isSending = false

        @Environment(\.colorScheme) private var scheme

        var body: some View {
            VStack(alignment: .leading, spacing: 12) {
                MarcelReply(text: said, jobLines: [])
                ApprovalCard(approval: approval, look: ApprovalCardSnapshotTests.look, isSending: isSending,
                             answer: { _ in })
            }
            .padding(16)
            .frame(maxWidth: .infinity)
            .background(Neutral.background(scheme).color)
        }
    }

    func testAMailThatWaitsForTheMembersYes() {
        Snapshot.assert(Conversation(said: "Here is the mail to Ann.", approval: Self.mail),
                        named: "ApprovalMail", padding: 0)
    }

    func testAnAnsweredCardHasNoButtons() {
        Snapshot.assert(Conversation(said: "I'll put it in your calendar.", approval: Self.event),
                        named: "ApprovalAnswered", padding: 0)
    }

    func testACleverTitleStaysAValue() {
        Snapshot.assert(Conversation(said: "Shall I?", approval: Self.clever),
                        named: "ApprovalClever", variants: [.light, .dark], padding: 0)
    }

    func testMarcelsOwnQuestionAfterOutsideContent() {
        Snapshot.assert(Conversation(said: "The mail says Ann's birthday is on 12 March.", approval: Self.memory),
                        named: "ApprovalMemory", variants: [.light, .dark], padding: 0)
    }

    func testNotKnownWhetherItWasDone() {
        Snapshot.assert(Conversation(said: "Here is the mail to Ann.", approval: Self.unknown),
                        named: "ApprovalNotKnown", variants: [.light, .dark], padding: 0)
    }

    func testWhileTheAnswerIsOnItsWay() {
        Snapshot.assert(Conversation(said: "Here is the mail to Ann.", approval: Self.mail, isSending: true),
                        named: "ApprovalSending", variants: [.light], padding: 0)
    }
}
