import SwiftUI

/// Fixed character geometry is rendered once per layout. No timer, shader or continuous GPU animation.
struct AsciiGlobe: View {
    @Environment(\.tea) private var c
    private struct Dot { let x, y: Double; let land: Bool; let opacity: Double }
    private static let continents: [[CGPoint]] = [
        [(-168,68),(-145,72),(-126,60),(-123,49),(-112,31),(-98,20),(-85,9),(-77,9),(-82,24),(-67,45),(-52,49),(-60,61),(-88,72)].map { CGPoint(x: $0.0, y: $0.1) },
        [(-81,12),(-66,9),(-49,-1),(-35,-8),(-43,-23),(-54,-36),(-69,-55),(-76,-30)].map { CGPoint(x: $0.0, y: $0.1) },
        [(-53,60),(-43,59),(-21,72),(-30,82),(-52,80),(-62,70)].map { CGPoint(x: $0.0, y: $0.1) },
        [(-18,36),(-3,37),(11,33),(32,31),(43,12),(51,11),(41,-13),(28,-35),(16,-33),(7,-12),(-7,5),(-17,15)].map { CGPoint(x: $0.0, y: $0.1) },
        [(-10,36),(-10,44),(-1,50),(-6,59),(10,58),(25,71),(43,68),(68,76),(120,70),(170,61),(145,42),(127,35),(105,5),(77,8),(64,25),(44,30),(28,42),(15,45),(9,37)].map { CGPoint(x: $0.0, y: $0.1) },
        [(-9,50),(-10,58),(-3,60),(2,52)].map { CGPoint(x: $0.0, y: $0.1) },
        [(44,-13),(50,-15),(49,-24),(43,-26)].map { CGPoint(x: $0.0, y: $0.1) }
    ]
    private static func contains(_ point: CGPoint, polygon: [CGPoint]) -> Bool {
        var inside = false; var j = polygon.count - 1
        for i in polygon.indices {
            let a = polygon[i], b = polygon[j]
            if ((a.y > point.y) != (b.y > point.y)) && point.x < (b.x-a.x)*(point.y-a.y)/(b.y-a.y)+a.x { inside.toggle() }
            j = i
        }
        return inside
    }
    private static let dots: [Dot] = {
        var dots: [Dot] = []
        for row in 0...62 {
            let y = Double(row) / 31 - 1
            for col in 0...74 {
                let x = Double(col) / 37 - 1
                let radius = x*x+y*y
                guard radius <= 1 else { continue }
                let z = sqrt(max(0, 1-radius))
                let longitude = atan2(x,z)*180 / .pi - 30
                let latitude = asin(-y)*180 / .pi
                let land = continents.contains { contains(CGPoint(x: longitude, y: latitude), polygon: $0) }
                let rim = radius > 0.94
                if land || rim || row % 5 == 0 && col % 2 == 0 {
                    dots.append(Dot(x: x, y: y, land: land || rim, opacity: land ? 0.55 + z*0.45 : (rim ? 0.65 : 0.21)))
                }
            }
        }
        return dots
    }()
    var body: some View {
        Canvas { context, size in
            let side = min(size.width, size.height) * 0.93
            let glyph = Text("·").font(.system(size: max(5, side/54), weight: .bold, design: .monospaced)).foregroundColor(c.accentText)
            for dot in Self.dots {
                var layer = context; layer.opacity = dot.opacity
                layer.draw(glyph, at: CGPoint(x: size.width/2 + dot.x*side/2, y: size.height/2 + dot.y*side/2))
            }
        }.aspectRatio(1, contentMode: .fit).accessibilityHidden(true)
    }
}

struct AsciiRouter: View {
    var variant: String = "ULTRA"
    @Environment(\.tea) private var c
    private struct Dot { let x,y: Double }
    private static let ultraDots = makeDots(ultra:true)
    private static let maxDots = makeDots(ultra:false)
    private static func makeDots(ultra:Bool) -> [Dot] {
        var output: [Dot] = []
        func line(_ a: (Double,Double), _ b: (Double,Double), spacing: Double = 0.014) {
            let distance = hypot(b.0-a.0,b.1-a.1); let count = max(1,Int(distance/spacing))
            for step in 0...count {
                let t = Double(step)/Double(count)
                output.append(Dot(x:a.0+(b.0-a.0)*t,y:a.1+(b.1-a.1)*t))
            }
        }
        // Four individually outlined antennas and a shallow perspective chassis.
        let antennas = ultra ? [(0.23,0.12,0.54),(0.43,0.08,0.51),(0.64,0.08,0.53),(0.85,0.12,0.56)] : [(0.23,0.12,0.54),(0.85,0.12,0.56)]
        for antenna in antennas {
            line((antenna.0,antenna.1+0.025),(antenna.0,antenna.2))
            line((antenna.0+0.022,antenna.1+0.025),(antenna.0+0.022,antenna.2))
            line((antenna.0,antenna.1+0.025),(antenna.0+0.01,antenna.1))
            line((antenna.0+0.01,antenna.1),(antenna.0+0.022,antenna.1+0.025))
        }
        let a=(0.24,0.52), b=(0.88,0.59), d=(0.06,0.73), e=(0.74,0.83)
        line(a,b); line(a,d); line(b,e); line(d,e)
        line(d,(0.06,0.88)); line(e,(0.74,0.97)); line((0.06,0.88),(0.74,0.97))
        line(b,(0.88,0.72)); line((0.88,0.72),(0.74,0.97))
        for row in 1...6 {
            let t=Double(row)/7
            line((a.0+(d.0-a.0)*t,a.1+(d.1-a.1)*t),(b.0+(e.0-b.0)*t,b.1+(e.1-b.1)*t),spacing:0.027)
        }
        return output
    }
    var body: some View {
        Canvas { context, size in
            let glyph=Text("·").font(.system(size: max(6,size.width/50),weight:.bold,design:.monospaced)).foregroundColor(c.accentText)
            for dot in (variant.hasSuffix("MAX") ? Self.maxDots : Self.ultraDots) { context.draw(glyph,at:CGPoint(x:dot.x*size.width,y:dot.y*size.height)) }
            let light=Text("●  ●  ●  ●").font(.system(size:7,design:.monospaced)).foregroundColor(c.accentText)
            context.draw(light,at:CGPoint(x:size.width*0.5,y:size.height*0.868))
        }.aspectRatio(1.5,contentMode:.fit).accessibilityHidden(true)
    }
}

struct TeaCup: View {
    @Environment(\.tea) private var c
    var body: some View {
        TeaText("  )\n (\n┌──┐◡\n└──┘",size:11).foregroundStyle(c.accentText).lineSpacing(-2).accessibilityHidden(true)
    }
}
