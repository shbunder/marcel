// swift-tools-version: 6.0
// MarcelCore: what the app knows about its backend, as plain Swift — the conversation's types, how a message is
// sent and its reply streamed back (`ChatTransport`), the pairing link, and where the pairing is kept (the Keychain
// and UserDefaults). Speaks to marcel-agent with URLSession only: no dependencies. See ../README.md.
import PackageDescription

let package = Package(
    name: "MarcelCore",
    // English is the language the code is written in; Localizable.xcstrings holds the Dutch (MAR-250).
    defaultLocalization: "en",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "MarcelCore", targets: ["MarcelCore"])],
    targets: [
        .target(name: "MarcelCore", resources: [.process("Localizable.xcstrings")]),
        // Fixtures/: event streams and a conversation recorded from a real marcel-agent, read by path.
        .testTarget(name: "MarcelCoreTests", dependencies: ["MarcelCore"], exclude: ["Fixtures"]),
    ]
)
