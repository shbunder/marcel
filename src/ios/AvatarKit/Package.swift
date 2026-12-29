// swift-tools-version: 6.0
// AvatarKit: draws the pixel avatars from their recipes (Sources/AvatarKit/Resources/recipes), one file per animal.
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
            resources: [.copy("Resources/recipes"), .process("Localizable.xcstrings")]
        ),
        .testTarget(name: "AvatarKitTests", dependencies: ["AvatarKit"], exclude: ["__Snapshots__", "Fixtures"]),
    ]
)
