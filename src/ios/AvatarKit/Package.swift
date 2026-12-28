// swift-tools-version: 6.0
// AvatarKit: draws the pixel avatars from their recipes (Sources/AvatarKit/Resources/recipes), one file per animal.
import PackageDescription

let package = Package(
    name: "AvatarKit",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "AvatarKit", targets: ["AvatarKit"])],
    targets: [
        .target(
            name: "AvatarKit",
            resources: [.copy("Resources/recipes")]
        ),
        .testTarget(name: "AvatarKitTests", dependencies: ["AvatarKit"], exclude: ["__Snapshots__", "Fixtures"]),
    ]
)
