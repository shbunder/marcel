import MarcelCore
import UIKit

/// Opens a filled-in message, mail, call or route for the member when Marcel asks (MAR-231). iOS's own Messages, Mail,
/// call question and Maps take it from there: the member sends or starts it, or does not. Nothing is sent from here,
/// and Marcel is told only that it was opened.
struct PhoneHandOff: PhoneAnswering {
    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        let handOff: HandOff
        do {
            handOff = try HandOff(arguments: question.arguments)
        } catch {
            return .wrongQuestion(error.sentence)
        }
        return await Self.open(handOff.url) ? .handedOff(handOff) : .couldNotOpen(handOff)
    }

    @MainActor
    private static func open(_ url: URL) async -> Bool {
        await UIApplication.shared.open(url, options: [:])
    }
}
