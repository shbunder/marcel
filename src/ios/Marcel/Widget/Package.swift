// swift-tools-version: 6.0
// MarcelWidget: what the home-screen widget draws (APP-WIDGET) — the member's avatar in its colours and "Ask Juno". The
// widget extension (Marcel/WidgetExtension) only reads the card and hands it to this view; a package of its own so its
// pictures are tested in the simulator, and so the widget does not carry the conversation's code. See ../../README.md.
import PackageDescription

let package = Package(
    name: "MarcelWidget",
    // English is the language the code is written in; Localizable.xcstrings holds the Dutch (MAR-250).
    defaultLocalization: "en",
    platforms: [.iOS(.v18), .macOS(.v15)],
    products: [.library(name: "MarcelWidget", targets: ["MarcelWidget"])],
    dependencies: [
        .package(path: "../../MarcelCore"),
        .package(path: "../../PixelKit"),
        .package(path: "../../AvatarKit"),
    ],
    targets: [
        .target(
            name: "MarcelWidget",
            dependencies: [
                .product(name: "MarcelCore", package: "MarcelCore"),
                .product(name: "PixelKit", package: "PixelKit"),
                .product(name: "AvatarKit", package: "AvatarKit"),
            ],
            resources: [.process("Localizable.xcstrings")]
        ),
        .testTarget(name: "MarcelWidgetTests", dependencies: ["MarcelWidget"], exclude: ["__Snapshots__"]),
    ]
)
