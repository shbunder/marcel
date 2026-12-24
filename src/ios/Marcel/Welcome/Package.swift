// swift-tools-version: 6.0
// MarcelWelcome: getting into the app — the welcome screen with the pairing scanner and the paste-a-link field, and
// the Face ID lock. A package of its own so its tests run in the simulator (the app target has none). See ../../README.md.
import PackageDescription

let package = Package(
    name: "MarcelWelcome",
    // English is the language the code is written in; Localizable.xcstrings holds the Dutch (MAR-250).
    defaultLocalization: "en",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "MarcelWelcome", targets: ["MarcelWelcome"])],
    dependencies: [
        .package(path: "../../PixelKit"),
        .package(path: "../../AvatarKit"),
    ],
    targets: [
        .target(
            name: "MarcelWelcome",
            dependencies: [
                .product(name: "PixelKit", package: "PixelKit"),
                .product(name: "AvatarKit", package: "AvatarKit"),
            ],
            resources: [.process("Localizable.xcstrings")]
        ),
        .testTarget(name: "MarcelWelcomeTests", dependencies: ["MarcelWelcome"], exclude: ["__Snapshots__"]),
    ]
)
