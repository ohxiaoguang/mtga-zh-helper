// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "mtga-zh-helper",
    platforms: [.macOS(.v13)],
    products: [
        .executable(name: "launcher", targets: ["Launcher"]),
        .executable(name: "mtga-activity", targets: ["ActivityProbe"])
    ],
    dependencies: [.package(url: "https://github.com/sparkle-project/Sparkle", exact: "2.11.1")],
    targets: [
        .target(name: "GameSafety"),
        .executableTarget(name: "ActivityProbe", dependencies: ["GameSafety"]),
        .target(name: "HelperCore"),
        .executableTarget(name: "Companion", dependencies: ["HelperCore"]),
        .executableTarget(name: "Manager", dependencies: ["HelperCore", .product(name: "Sparkle", package: "Sparkle")],
                          linkerSettings: [.unsafeFlags(["-Xlinker", "-rpath", "-Xlinker", "@executable_path/../Frameworks"])]),
        .executableTarget(name: "Launcher", dependencies: ["GameSafety","HelperCore"]),
        .testTarget(name: "LauncherTests", dependencies: ["Launcher", "HelperCore"])
    ]
)
