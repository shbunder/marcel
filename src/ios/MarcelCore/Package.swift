// swift-tools-version: 6.0
// MarcelCore: what the app knows about its backend, as plain Swift — the conversation's types, how a message is
// sent and its reply streamed back (`ChatTransport`), the pairing link, and where the pairing is kept (the Keychain
// and UserDefaults). No dependencies and no network code yet: the transport and the pairing are stand-ins.
// See ../README.md.
import PackageDescription

let package = Package(
    name: "MarcelCore",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "MarcelCore", targets: ["MarcelCore"])],
    targets: [
        .target(name: "MarcelCore"),
        .testTarget(name: "MarcelCoreTests", dependencies: ["MarcelCore"]),
    ]
)
