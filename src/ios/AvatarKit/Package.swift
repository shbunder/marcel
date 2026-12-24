// swift-tools-version: 6.0
// AvatarKit: plays the pixel avatar's sprite sheet. The bundled sheets in Sources/AvatarKit/Resources are the pink
// giraffe the owner approved, in a light and a dark version: the stand-in avatar until avatars are drawn by code.
import PackageDescription

let package = Package(
    name: "AvatarKit",
    // English is the language the code is written in; Localizable.xcstrings holds the Dutch (MAR-250).
    defaultLocalization: "en",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "AvatarKit", targets: ["AvatarKit"])],
    targets: [
        .target(
            name: "AvatarKit",
            resources: [
                .copy("Resources/marcel-giraffe.png"), .copy("Resources/marcel-giraffe.json"),
                .copy("Resources/marcel-giraffe-dark.png"), .copy("Resources/marcel-giraffe-dark.json"),
                .process("Localizable.xcstrings"),
            ]
        ),
        .testTarget(name: "AvatarKitTests", dependencies: ["AvatarKit"], exclude: ["__Snapshots__", "Fixtures"]),
    ]
)
