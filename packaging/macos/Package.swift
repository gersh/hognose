// swift-tools-version:5.9
// The macOS app: build-app.sh builds it (universal), bundles it and makes the DMG.
import PackageDescription

let package = Package(
    name: "Hognose",
    platforms: [.macOS(.v13)],
    targets: [
        .executableTarget(
            name: "Hognose",
            path: "Sources/Hognose",
            linkerSettings: [.linkedFramework("Virtualization"), .linkedFramework("AppKit")]
        ),
    ]
)
