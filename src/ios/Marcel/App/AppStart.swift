import Foundation
import MarcelCore

/// What the app starts with: how it pairs and what answers in the conversation. The demo also skips the Face ID
/// lock and sends a message by itself.
struct AppStart {
    var pairing: Pairing
    var transport: any ChatTransport
    /// Face ID (or the passcode) before the app opens. Off only in the demo, where nobody is there to unlock it.
    var locks = true
    /// A message the app sends by itself once the conversation shows.
    var firstMessage: String?

    /// A normal launch. Both halves are stand-ins today: pairing accepts any well-formed link without a network
    /// call, and the conversation answers with canned text.
    static let normal = AppStart(pairing: Pairing(service: StandInPairingService()), transport: CannedTransport())

    static var current: AppStart {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains(demoArgument) { return demo }
        #endif
        return normal
    }
}

#if DEBUG
extension AppStart {
    /// `make run-demo` passes this. Read from the launch arguments only, never from a stored setting, and compiled
    /// out of release builds: a normal launch cannot turn the demo on.
    static let demoArgument = "-MarcelDemo"

    /// For development and screenshots: already paired, not locked, with one message sent by itself. Everything is
    /// kept in memory, so nothing of the demo is there at the next launch.
    static var demo: AppStart {
        let backend = PairedBackend(address: URL(string: "https://demo.invalid")!)
        return AppStart(
            pairing: Pairing(service: StandInPairingService(), tokens: DemoTokens(), backends: DemoBackends(backend)),
            transport: CannedTransport(),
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
