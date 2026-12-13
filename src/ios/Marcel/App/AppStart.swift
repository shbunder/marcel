import Foundation
import MarcelCore
import PixelKit

/// What the app starts with: how it pairs, what answers in the conversation, and where unsent messages are kept.
/// The development switches below are compiled out of release builds.
struct AppStart {
    var pairing: Pairing
    /// The conversation's transport for the backend this phone is paired with.
    var transport: (PairedBackend) -> any ChatTransport
    var unsent: any UnsentStore
    /// Face ID (or the passcode) before the app opens. Off only in the demo, where nobody is there to unlock it.
    var locks = true
    /// A message the app sends by itself once the conversation has loaded.
    var firstMessage: String?
    /// A pairing link the welcome screen uses by itself, as if it had been pasted.
    var pairingLink: String?
    /// Opens the sheet behind the avatar at once.
    var showsSheet = false
    /// The member's colours, for every screen. The pink giraffe's until "Create your Marcel" exists.
    var look = MemberLook.pinkGiraffe

    /// A normal launch: pairing and the conversation go to the real backend.
    static var normal: AppStart {
        let tokens = KeychainTokenStore()
        return AppStart(
            pairing: Pairing(service: BackendPairingService(), tokens: tokens),
            transport: { BackendTransport(address: $0.address, tokens: tokens) },
            unsent: UserDefaultsUnsentStore())
    }

    static var current: AppStart {
        #if DEBUG
        return development(ProcessInfo.processInfo.arguments)
        #else
        return normal
        #endif
    }
}

#if DEBUG
extension AppStart {
    /// `make run-demo` passes this: stand-ins only, nothing stored, no backend needed.
    static let demoArgument = "-MarcelDemo"
    /// `-MarcelPairingLink <link>`: pair with this link at the welcome screen, as if it had been pasted. Real pairing,
    /// real Keychain: for pointing the app at a backend on the laptop.
    static let pairingLinkArgument = "-MarcelPairingLink"
    /// `-MarcelSay <text>`: send this message once the conversation has loaded.
    static let sayArgument = "-MarcelSay"
    /// `-MarcelShowSheet`: open the sheet behind the avatar at once.
    static let sheetArgument = "-MarcelShowSheet"
    /// `-MarcelNoLock`: no Face ID or passcode, for a simulator nobody can type a passcode into.
    static let noLockArgument = "-MarcelNoLock"

    /// Read from the launch arguments only, never from a stored setting, and compiled out of release builds: a normal
    /// launch cannot turn any of this on.
    static func development(_ arguments: [String]) -> AppStart {
        func value(after flag: String) -> String? {
            guard let at = arguments.firstIndex(of: flag), arguments.indices.contains(at + 1) else { return nil }
            return arguments[at + 1]
        }
        var start = arguments.contains(demoArgument) ? demo : normal
        start.pairingLink = value(after: pairingLinkArgument)
        start.firstMessage = value(after: sayArgument) ?? start.firstMessage
        start.showsSheet = arguments.contains(sheetArgument)
        if arguments.contains(noLockArgument) { start.locks = false }
        return start
    }

    /// For development and screenshots: already paired, not locked, a short conversation with one tool step, and one
    /// message sent by itself. Everything is kept in memory, so nothing of the demo is there at the next launch.
    static var demo: AppStart {
        let backend = PairedBackend(address: URL(string: "https://demo.invalid")!,
                                    pairedAt: Date(timeIntervalSinceNow: -86_400 * 3))
        let asked = Date(timeIntervalSinceNow: -600)
        let history = [
            ChatMessage(id: "demo-1", author: .member, text: "What is the weather like in Ghent?", time: asked),
            ChatMessage(id: "demo-2", author: .marcel, text: "Sunny and 12 degrees in Ghent this afternoon.",
                        time: asked, work: Work(steps: ["weather"], started: asked, finished: asked + 6)),
        ]
        return AppStart(
            pairing: Pairing(service: BackendPairingService(), tokens: DemoTokens(), backends: DemoBackends(backend)),
            transport: { _ in CannedTransport(history: history) },
            unsent: MemoryUnsentStore(),
            locks: false,
            firstMessage: "What can you do?")
    }
}

private struct DemoTokens: TokenStore {
    func token() throws -> String? { "demo-token" }
    func save(_ token: String) throws {}
    func delete() throws {}
}

private struct DemoBackends: PairedBackendStore {
    let backend: PairedBackend
    init(_ backend: PairedBackend) { self.backend = backend }
    func load() -> PairedBackend? { backend }
    func save(_ backend: PairedBackend) throws {}
    func clear() {}
}
#endif
