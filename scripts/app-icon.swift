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

    // 大图保留叠牌与日落山景，小图突出中文对话框。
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
        ctx.saveGState()
        let art = rounded(CGRect(x: 309, y: 221, width: 406, height: 436), 16)
        ctx.addPath(art)
        ctx.clip()
        paint(art, [0x372357, 0xe55737, 0xffb544, 0xffdd78])
        func sparkle(_ x: CGFloat, _ y: CGFloat, _ radius: CGFloat) {
            ctx.saveGState()
            ctx.translateBy(x: x, y: y)
            ctx.move(to: CGPoint(x: 0, y: -radius))
            for i in 0..<4 {
                let t = CGAffineTransform(rotationAngle: .pi / 2 * CGFloat(i))
                ctx.addQuadCurve(to: CGPoint(x: radius, y: 0).applying(t), control: CGPoint(x: 1, y: -1).applying(t))
            }
            ctx.setFillColor(color(0xfff4ba))
            ctx.fillPath()
            ctx.restoreGState()
        }
        sparkle(369, 302, 30)
        sparkle(405, 266, 12)
        sparkle(630, 281, 19)
        let sun = CGPath(ellipseIn: CGRect(x: 400, y: 272, width: 224, height: 224), transform: nil)
        paint(sun, [0xffffeb, 0xffdb73])
        func ridge(_ points: [CGPoint], _ colors: [Int]) {
            let path = CGMutablePath()
            path.addLines(between: points)
            path.closeSubpath()
            paint(path, colors)
        }
        ridge([CGPoint(x: 300, y: 366), CGPoint(x: 405, y: 445), CGPoint(x: 443, y: 422),
               CGPoint(x: 506, y: 467), CGPoint(x: 617, y: 347), CGPoint(x: 646, y: 372),
               CGPoint(x: 721, y: 291), CGPoint(x: 721, y: 670), CGPoint(x: 300, y: 670)],
              [0xff9766, 0x8c294c])
        ridge([CGPoint(x: 300, y: 422), CGPoint(x: 351, y: 463), CGPoint(x: 466, y: 368),
               CGPoint(x: 552, y: 474), CGPoint(x: 592, y: 443), CGPoint(x: 721, y: 543),
               CGPoint(x: 721, y: 670), CGPoint(x: 300, y: 670)], [0x57204c, 0x170f30])
        ridge([CGPoint(x: 466, y: 368), CGPoint(x: 552, y: 474), CGPoint(x: 514, y: 450),
               CGPoint(x: 524, y: 478)], [0xffd682, 0xde593d])
        ridge([CGPoint(x: 300, y: 478), CGPoint(x: 465, y: 548), CGPoint(x: 538, y: 536),
               CGPoint(x: 721, y: 410), CGPoint(x: 721, y: 670), CGPoint(x: 300, y: 670)],
              [0x1b1736, 0x141020])
        ctx.restoreGState()
    }

    // 手绘「中文」两字，避免细笔画在 Dock 小尺寸下消失。
    ctx.saveGState()
    ctx.translateBy(x: 512, y: small ? 484 : 640)
    if small { ctx.scaleBy(x: 1.34, y: 1.6) }
    let bubble = CGRect(x: -267, y: -128, width: 534, height: 256)
    func speechBubble(inset: CGFloat) -> CGPath {
        let path = CGMutablePath()
        path.addPath(rounded(bubble.insetBy(dx: inset, dy: inset), 55 - inset))
        path.addLines(between: [CGPoint(x: 10 - inset * 2, y: 110),
                                CGPoint(x: -135 + inset * 1.8, y: 209 - inset * 2.2),
                                CGPoint(x: -104 + inset, y: 110)])
        path.closeSubpath()
        return path
    }
    if !small { paint(speechBubble(inset: 0), [0xfff1b5, 0xffaf51, 0xffebac]) }
    paint(speechBubble(inset: small ? 0 : 8), [0xf34826, 0xb81320, 0x850d25])

    let ink = color(0xfff5d9)
    ctx.setStrokeColor(ink)
    ctx.setLineWidth(small ? 32 : 23)
    ctx.setLineJoin(.round)
    ctx.setLineCap(.square)
    ctx.stroke(CGRect(x: -197, y: -40, width: 153, height: 84))
    func stroke(_ a: CGFloat, _ b: CGFloat, _ c: CGFloat, _ d: CGFloat) {
        ctx.move(to: CGPoint(x: a, y: b))
        ctx.addLine(to: CGPoint(x: c, y: d))
        ctx.strokePath()
    }
    stroke(-120, -78, -120, 82)
    stroke(111, -81, 124, -64)
    stroke(37, -39, 204, -39)
    ctx.move(to: CGPoint(x: 169, y: -31))
    ctx.addQuadCurve(to: CGPoint(x: 38, y: 80), control: CGPoint(x: 144, y: 43))
    ctx.move(to: CGPoint(x: 69, y: -28))
    ctx.addQuadCurve(to: CGPoint(x: 204, y: 80), control: CGPoint(x: 114, y: 52))
    ctx.strokePath()
    ctx.restoreGState()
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
