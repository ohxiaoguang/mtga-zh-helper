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
    paint(rounded(tile, 186), [0xffdf9a, 0x553129, 0xec8140], shadow: 20)
    paint(rounded(tile.insetBy(dx: 5, dy: 5), 181), [0x372138, 0x101020, 0x541a10])
    let small = pixels <= 32

    // 两张侧牌衬托正面的火焰徽记。小尺寸直接在底板上绘制徽记。
    if !small {
        for side: CGFloat in [-1, 1] {
            ctx.saveGState()
            ctx.translateBy(x: 512 + side * 129, y: 542)
            ctx.rotate(by: side * .pi / 10)
            let card = CGRect(x: -180, y: -245, width: 360, height: 490)
            paint(rounded(card, 32), [0xffedbd, 0xb86a35, 0x58221a], shadow: 20)
            paint(rounded(card.insetBy(dx: 9, dy: 9), 24),
                  side < 0 ? [0x596799, 0x23213c, 0x110e1f] : [0x832b27, 0x451422, 0x120b1c])
            ctx.restoreGState()
        }
        let face = CGRect(x: 277, y: 187, width: 470, height: 650)
        paint(rounded(face, 42), [0xffedba, 0x9a4826, 0xffce74, 0x853025], shadow: 35)
        paint(rounded(face.insetBy(dx: 9, dy: 9), 34), [0x302236, 0x110e1c, 0x37141b])
        let rim = rounded(face.insetBy(dx: 22, dy: 22), 22)
        ctx.addPath(rim)
        ctx.setLineWidth(3)
        ctx.setStrokeColor(color(0xffbc6a, 0.52))
        ctx.strokePath()
    }

    ctx.saveGState()
    ctx.translateBy(x: 512, y: small ? 512 : 474)
    if small { ctx.scaleBy(x: 1.75, y: 1.55) }
    // 五道火舌汇成下方的尖锋。左右镜像，保留尖锋之间的负空间。
    let flame = CGMutablePath()
    for side: CGFloat in [1, -1] {
        let half = CGMutablePath()
        half.move(to: CGPoint(x: 0, y: -222))
        half.addQuadCurve(to: CGPoint(x: 40, y: 20), control: CGPoint(x: 38, y: -90))
        half.addQuadCurve(to: CGPoint(x: 99, y: -155), control: CGPoint(x: 72, y: -23))
        half.addQuadCurve(to: CGPoint(x: 88, y: 54), control: CGPoint(x: 126, y: -60))
        half.addQuadCurve(to: CGPoint(x: 191, y: -45), control: CGPoint(x: 145, y: 15))
        half.addCurve(to: CGPoint(x: 0, y: 220), control1: CGPoint(x: 165, y: 101),
                      control2: CGPoint(x: 45, y: 94))
        half.closeSubpath()
        flame.addPath(half, transform: CGAffineTransform(scaleX: side, y: 1))
    }
    ctx.setShadow(offset: .zero, blur: 42 * scale, color: color(0xff4d00, 0.86))
    ctx.addPath(flame)
    ctx.setFillColor(color(0xff6a00))
    ctx.fillPath()
    ctx.setShadow(offset: .zero, blur: 0, color: nil)
    ctx.addPath(flame)
    ctx.clip()
    let fire = [0xfff8bd, 0xffb024, 0xff580a, 0xfd2612].map { color($0) }
    ctx.drawLinearGradient(CGGradient(colorsSpace: space, colors: fire as CFArray, locations: nil)!,
                           start: CGPoint(x: 0, y: -220), end: CGPoint(x: 0, y: 220), options: [])
    ctx.restoreGState()

    // 按白蓝黑红绿排列法术力色珠。
    if !small {
        let gems = [0xffefb3, 0x229fff, 0x292239, 0xff3921, 0x22c881]
        for (i, gem) in gems.enumerated() {
            let rect = CGRect(x: 512 + (i - 2) * 68 - 23, y: 732, width: 46, height: 46)
            paint(CGPath(ellipseIn: rect, transform: nil), [0xffeca4, 0x9c5129])
            let inner = CGPath(ellipseIn: rect.insetBy(dx: 3, dy: 3), transform: nil)
            paint(inner, [0xffffff, gem, gem, 0x180a22])
        }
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
