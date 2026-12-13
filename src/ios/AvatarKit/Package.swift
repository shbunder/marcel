// swift-tools-version: 6.0
// AvatarKit: plays the pixel avatar's sprite sheet. The bundled sheet in Sources/AvatarKit/Resources is the giraffe
// the Pixel Zoo drew for the October 2026 app: the stand-in avatar until avatars are drawn by code.
import PackageDescription

let package = Package(
    name: "AvatarKit",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "AvatarKit", targets: ["AvatarKit"])],
    targets: [
        .target(
            name: "AvatarKit",
            resources: [
                .copy("Resources/giraffe-rose-professional.png"), .copy("Resources/giraffe-rose-professional.json"),
            ]
        ),
        .testTarget(name: "AvatarKitTests", dependencies: ["AvatarKit"], exclude: ["__Snapshots__", "Fixtures"]),
    ]
)
