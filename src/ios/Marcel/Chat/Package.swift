// swift-tools-version: 6.0
// MarcelChat: the one conversation — the member's messages, Marcel's replies appearing as they are written, the
// avatar and the composer. It knows the backend only as a `ChatTransport` (MarcelCore). A package of its own so its
// tests run in the simulator (the app target has none). See ../../README.md.
import PackageDescription

let package = Package(
    name: "MarcelChat",
    // English is the language the code is written in; Localizable.xcstrings holds the Dutch (MAR-250).
    defaultLocalization: "en",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "MarcelChat", targets: ["MarcelChat"])],
    dependencies: [
        .package(path: "../../MarcelCore"),
        .package(path: "../../PixelKit"),
        .package(path: "../../AvatarKit"),
        .package(path: "../Widget"),
    ],
    targets: [
        .target(
            name: "MarcelChat",
            dependencies: [
                .product(name: "MarcelCore", package: "MarcelCore"),
                .product(name: "PixelKit", package: "PixelKit"),
                .product(name: "AvatarKit", package: "AvatarKit"),
                .product(name: "MarcelWidget", package: "Widget"),
            ],
            resources: [.process("Localizable.xcstrings")]
        ),
        .testTarget(name: "MarcelChatTests", dependencies: ["MarcelChat"], exclude: ["__Snapshots__"]),
    ]
)
