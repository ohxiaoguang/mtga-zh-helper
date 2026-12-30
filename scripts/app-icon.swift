// 从同一套矢量路径生成标准和 Retina 图标，不依赖本机字体或游戏资源。
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

let output = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let space = CGColorSpace(name: CGColorSpace.sRGB)!

func color(_ rgb: Int, _ alpha: CGFloat = 1) -> CGColor {
    let components = [16, 8, 0].map { CGFloat((rgb >> $0) & 255) / 255 }
    return CGColor(colorSpace: space, components: components + [alpha])!
}

func render(_ pixels: Int) -> CGImage {
    let ctx = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8,
                        bytesPerRow: 0, space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let scale = CGFloat(pixels) / 1024
    ctx.translateBy(x: 0, y: CGFloat(pixels))
    ctx.scaleBy(x: scale, y: -scale)
    func rounded(_ rect: CGRect, _ radius: CGFloat) -> CGPath {
        CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
    }
    func paint(_ path: CGPath, _ colors: [Int], shadow: CGFloat = 0) {
        ctx.saveGState()
        if shadow > 0 {
            ctx.setShadow(offset: CGSize(width: 0, height: -shadow * scale / 2),
                          blur: shadow * scale, color: color(0x080425, 0.8))
            ctx.addPath(path)
            ctx.fillPath()
            ctx.setShadow(offset: .zero, blur: 0, color: nil)
        }
        ctx.addPath(path)
        ctx.clip()
        let rect = path.boundingBoxOfPath
        let gradient = CGGradient(colorsSpace: space, colors: colors.map { color($0) } as CFArray, locations: nil)!
        ctx.drawLinearGradient(gradient, start: rect.origin, end: CGPoint(x: rect.maxX, y: rect.maxY), options: [])
        ctx.restoreGState()
    }

    let tile = CGRect(x: 100, y: 100, width: 824, height: 824)
    paint(rounded(tile, 186), [0x7763ff, 0x190949, 0x915fff], shadow: 20)
    paint(rounded(tile.insetBy(dx: 5, dy: 5), 181), [0x0b103e, 0x27096e, 0x6c12df])
    let small = pixels <= 32
    for side: CGFloat in [-1, 1] {
        ctx.saveGState()
        ctx.translateBy(x: 512 + side * 167, y: 530)
        ctx.rotate(by: side * .pi / 9)
        let card = CGRect(x: -142, y: -232, width: 284, height: 464)
        paint(rounded(card, 50), side < 0 ? [0x85eeff, 0x215aff] : [0x95fff5, 0x00ccc4], shadow: 26)
        paint(rounded(card.insetBy(dx: 14, dy: 14), 36),
              side < 0 ? [0x237cff, 0x1126ab] : [0x00e7db, 0x00647e])
        ctx.restoreGState()
    }

    let face = CGRect(x: 302, y: 222, width: 420, height: 580)
    paint(rounded(face, 60), [0xfff9b4, 0xffcd4a, 0xd48a10, 0xffef8c], shadow: 36)
    paint(rounded(face.insetBy(dx: 16, dy: 16), 44), [0xfff4de, 0xfffdf5, 0xf5dfbf])

    // 「中」字竖笔收成剑尖。小图标扩大字腔，省去角星。
    ctx.setFillColor(color(0x1e0b49))
    let frame = CGRect(x: 356, y: 416, width: 312, height: 141)
    ctx.addPath(rounded(frame, 9))
    ctx.addRect(frame.insetBy(dx: 46, dy: small ? 35 : 26))
    ctx.fillPath(using: .evenOdd)
    let blade = CGMutablePath()
    blade.move(to: CGPoint(x: 469, y: 336))
    blade.addQuadCurve(to: CGPoint(x: 555, y: 336), control: CGPoint(x: 512, y: 325))
    blade.addQuadCurve(to: CGPoint(x: 538, y: 374), control: CGPoint(x: 538, y: 348))
    blade.addLine(to: CGPoint(x: 538, y: 668))
    blade.addLine(to: CGPoint(x: 512, y: 732))
    blade.addLine(to: CGPoint(x: 486, y: 668))
    blade.addLine(to: CGPoint(x: 486, y: 374))
    blade.addQuadCurve(to: CGPoint(x: 469, y: 336), control: CGPoint(x: 486, y: 348))
    ctx.addPath(blade)
    ctx.fillPath()
    if !small {
        ctx.translateBy(x: 648, y: 306)
        let star = CGMutablePath()
        star.move(to: CGPoint(x: 0, y: -49))
        for i in 0..<4 {
            let t = CGAffineTransform(rotationAngle: CGFloat(i) * .pi / 2)
            star.addQuadCurve(to: CGPoint(x: 49, y: 0).applying(t), control: CGPoint(x: 4, y: -4).applying(t))
        }
        paint(star, [0xffdc29, 0xe78800])
    }
    return ctx.makeImage()!
}

for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let suffix = scale == 2 ? "@2x" : ""
        let url = output.appendingPathComponent("icon_\(size)x\(size)\(suffix).png")
        let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil)!
        CGImageDestinationAddImage(dest, render(size * scale), nil)
        guard CGImageDestinationFinalize(dest) else { exit(1) }
    }
}
