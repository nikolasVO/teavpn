import SwiftUI

/// Static local point art: no textures, timers or network dependencies.
struct TVAsciiGlobe: View {
    @Environment(\.colorScheme) private var scheme
    var body: some View {
        Canvas { context, size in
            let radius = min(size.width, size.height) * 0.46
            for row in -24...24 { for col in -24...24 {
                let x = Double(col)/24, y = Double(row)/24, r = x*x+y*y
                guard r <= 1 else { continue }
                let lat = asin(-y), lon = atan2(x, sqrt(1-r)) - 0.45
                let land = tvTerminalLand(lon * 180 / .pi, lat * 180 / .pi)
                if land || r > 0.94 {
                    let dot = radius * 0.008
                    let rect = CGRect(x: size.width/2+x*radius-dot, y: size.height/2+y*radius-dot, width: dot*2, height: dot*2)
                    context.fill(Path(ellipseIn: rect), with: .color(TeaTV.accent(scheme).opacity(r > 0.94 ? 0.55 : 0.9)))
                }
            } }
        }.accessibilityHidden(true)
    }
}
struct TVAsciiRouter: View {
    @Environment(\.colorScheme) private var scheme
    var body: some View {
        Canvas { context, size in
            let lines: [[CGPoint]] = [
                [.init(x:72,y:138),.init(x:72,y:43),.init(x:79,y:33),.init(x:86,y:43),.init(x:86,y:130)],
                [.init(x:137,y:127),.init(x:137,y:30),.init(x:144,y:20),.init(x:151,y:30),.init(x:151,y:122)],
                [.init(x:210,y:127),.init(x:210,y:30),.init(x:217,y:20),.init(x:224,y:30),.init(x:224,y:133)],
                [.init(x:278,y:137),.init(x:278,y:42),.init(x:285,y:32),.init(x:292,y:42),.init(x:292,y:144)],
                [.init(x:40,y:158),.init(x:93,y:127),.init(x:318,y:144),.init(x:273,y:183),.init(x:40,y:172),.init(x:40,y:158),.init(x:273,y:170),.init(x:318,y:144),.init(x:318,y:183),.init(x:273,y:215),.init(x:40,y:197),.init(x:40,y:172)],
                [.init(x:273,y:170),.init(x:273,y:215)], [.init(x:64,y:151),.init(x:274,y:164)], [.init(x:81,y:140),.init(x:288,y:155)]
            ]
            for line in lines {
                for (a,b) in zip(line,line.dropFirst()) {
                    let start = CGPoint(x:a.x/360*size.width,y:a.y/230*size.height)
                    let end = CGPoint(x:b.x/360*size.width,y:b.y/230*size.height)
                    let count = max(1,Int(hypot(end.x-start.x,end.y-start.y)/(size.width/110)))
                    for i in 0...count {
                        let t = CGFloat(i)/CGFloat(count), dot = size.width/400
                        let rect = CGRect(x:start.x+(end.x-start.x)*t-dot,y:start.y+(end.y-start.y)*t-dot,width:dot*2,height:dot*2)
                        context.fill(Path(ellipseIn:rect),with:.color(TeaTV.accent(scheme)))
                    }
                }
            }
            for i in 0..<4 {
                let dot = size.width/180
                context.fill(Path(ellipseIn: CGRect(x:CGFloat(139+i*16)/360*size.width-dot,y:CGFloat(187+i)/230*size.height-dot,width:dot*2,height:dot*2)),with:.color(TeaTV.accent(scheme)))
            }
        }.accessibilityHidden(true)
    }
}
struct TVTeaMark: View {
    @Environment(\.colorScheme) private var scheme
    var body: some View {
        Canvas { context,size in
            let lines: [[CGPoint]] = [
                [.init(x:8,y:24),.init(x:35,y:24),.init(x:35,y:34),.init(x:30,y:42),.init(x:14,y:42),.init(x:8,y:34),.init(x:8,y:24)],
                [.init(x:35,y:27),.init(x:42,y:27),.init(x:42,y:34),.init(x:35,y:38)],
                [.init(x:3,y:46),.init(x:40,y:46)],
                [.init(x:22,y:19),.init(x:18,y:13),.init(x:23,y:8),.init(x:21,y:3)]
            ]
            for line in lines {
                var path = Path()
                for (index,p) in line.enumerated() {
                    let point = CGPoint(x:p.x/48*size.width,y:p.y/48*size.height)
                    if index == 0 {path.move(to:point)} else {path.addLine(to:point)}
                }
                context.stroke(path,with:.color(TeaTV.accent(scheme)),lineWidth:1.5)
            }
        }.frame(width:44,height:44).accessibilityHidden(true)
    }
}

private let tvContinents: [[CGPoint]] = [
    [CGPoint(x:-168,y:72),CGPoint(x:-132,y:70),CGPoint(x:-126,y:50),CGPoint(x:-119,y:48),CGPoint(x:-112,y:32),CGPoint(x:-98,y:18),CGPoint(x:-87,y:15),CGPoint(x:-80,y:25),CGPoint(x:-81,y:30),CGPoint(x:-64,y:45),CGPoint(x:-52,y:50),CGPoint(x:-60,y:60),CGPoint(x:-83,y:60),CGPoint(x:-95,y:72),CGPoint(x:-120,y:72),CGPoint(x:-150,y:62)],
    [CGPoint(x:-55,y:83),CGPoint(x:-20,y:80),CGPoint(x:-20,y:65),CGPoint(x:-42,y:59),CGPoint(x:-60,y:70)],
    [CGPoint(x:-82,y:12),CGPoint(x:-72,y:11),CGPoint(x:-60,y:5),CGPoint(x:-50,y:-2),CGPoint(x:-35,y:-6),CGPoint(x:-40,y:-22),CGPoint(x:-52,y:-35),CGPoint(x:-68,y:-55),CGPoint(x:-73,y:-44),CGPoint(x:-70,y:-25),CGPoint(x:-80,y:-5)],
    [CGPoint(x:-18,y:35),CGPoint(x:-2,y:37),CGPoint(x:14,y:33),CGPoint(x:31,y:31),CGPoint(x:35,y:17),CGPoint(x:51,y:11),CGPoint(x:44,y:-12),CGPoint(x:33,y:-32),CGPoint(x:20,y:-35),CGPoint(x:13,y:-18),CGPoint(x:10,y:0),CGPoint(x:-5,y:5),CGPoint(x:-18,y:15)],
    [CGPoint(x:-10,y:36),CGPoint(x:-10,y:44),CGPoint(x:2,y:50),CGPoint(x:8,y:55),CGPoint(x:0,y:58),CGPoint(x:10,y:71),CGPoint(x:29,y:70),CGPoint(x:40,y:55),CGPoint(x:60,y:55),CGPoint(x:80,y:73),CGPoint(x:130,y:70),CGPoint(x:170,y:60),CGPoint(x:155,y:45),CGPoint(x:130,y:35),CGPoint(x:120,y:20),CGPoint(x:105,y:2),CGPoint(x:90,y:20),CGPoint(x:75,y:5),CGPoint(x:67,y:25),CGPoint(x:50,y:30),CGPoint(x:35,y:30),CGPoint(x:30,y:40),CGPoint(x:15,y:40),CGPoint(x:10,y:36)],
    [CGPoint(x:-8,y:50),CGPoint(x:2,y:51),CGPoint(x:-2,y:59),CGPoint(x:-7,y:58)],
    [CGPoint(x:44,y:-12),CGPoint(x:50,y:-15),CGPoint(x:47,y:-25),CGPoint(x:44,y:-23)],
    [CGPoint(x:112,y:-11),CGPoint(x:136,y:-12),CGPoint(x:154,y:-25),CGPoint(x:146,y:-39),CGPoint(x:116,y:-34)]
]
private func tvTerminalLand(_ x: Double, _ y: Double) -> Bool {
    tvContinents.contains { polygon in
        var inside = false
        var j = polygon.count - 1
        for i in polygon.indices {
            let a = polygon[i], b = polygon[j]
            if (a.y > y) != (b.y > y), x < (b.x-a.x)*(y-a.y)/(b.y-a.y)+a.x { inside.toggle() }
            j = i
        }
        return inside
    }
}
