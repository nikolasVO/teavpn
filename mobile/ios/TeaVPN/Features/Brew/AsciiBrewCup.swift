import SwiftUI
import CoreText
#if canImport(UIKit)
import UIKit
#else
import AppKit
#endif

/// Orthographic 3-D glass mesh, sampled into a fixed, depth-aware character grid.
/// The business state is supplied by the caller; this view only visualises it.
struct AsciiBrewCup: View {
    let strength: Double
    let taps: Int
    let cup: String
    let drops: [Date]
    var preview = false
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reducedMotion
    @Environment(\.displayScale) private var displayScale
    @State private var recentlyTapped = false

    var body: some View {
        let cadence = recentlyTapped ? (ProcessInfo.processInfo.isLowPowerModeEnabled ? 1.0/15 : 1.0/60) : 1.0/10
        TimelineView(.animation(minimumInterval: cadence, paused: preview || reducedMotion || scenePhase != .active)) { frame in
            Canvas(rendersAsynchronously: true) { context, size in
                draw(context: &context, size: size, date: frame.date)
            }
        }.accessibilityHidden(true) // The enclosing cup button supplies its semantic label/value.
            .task(id:drops.last) {
                guard !preview, !reducedMotion, let last = drops.last else { recentlyTapped = false; return }
                let remaining = 1.4 + last.timeIntervalSinceNow
                guard remaining > 0 else { recentlyTapped = false; return }
                recentlyTapped = true
                do { try await Task.sleep(nanoseconds:UInt64(remaining*1_000_000_000)) } catch { return }
                // TimelineView ticks do not reevaluate its parent's cadence.
                // End the 60 Hz burst even when no new model update arrives.
                recentlyTapped = false
            }
    }

    private func draw(context: inout GraphicsContext, size: CGSize, date: Date) {
        let time = (preview || reducedMotion) ? 0 : date.timeIntervalSinceReferenceDate
        let power = max(0, min(1, strength/100))
        let variant = ["MATCHA":1,"SENCHA":2,"DARK TEA":3,"TEA ULTRA":4,"TEA LEGEND":5][cup] ?? 0
        let widths = [1.0,1.04,0.96,1.0,1.05,0.98], heights = [1.0,0.96,1.04,1.02,1.04,1.06]
        let active = drops.filter { date.timeIntervalSince($0) >= 0 && date.timeIntervalSince($0) < 1.15 }
        let pulse = active.map { max(0, 1 - date.timeIntervalSince($0)/0.12) }.max() ?? 0
        let scale = min(size.width/2.45,size.height/2.48)
        let pulseScale = 1 - 0.025*pulse
        context.translateBy(x:size.width*0.43,y:size.height*0.58)
        context.scaleBy(x:pulseScale,y:pulseScale)
        context.translateBy(x:-size.width*0.43,y:-size.height*0.58)
        let tilt = 0.24, yaw = 0.18
        func project(_ x: Double,_ y: Double,_ z: Double) -> CGPoint {
            let xRotated = x*widths[variant]*cos(yaw)+z*sin(yaw)
            let zRotated = z*cos(yaw)-x*widths[variant]*sin(yaw)
            return CGPoint(x:size.width*0.43+xRotated*scale,
                           y:size.height*0.58-(y*heights[variant]-zRotated*tilt)*scale)
        }
        let glass = Color(red:0.68,green:0.77,blue:0.62)
        let highlight = Color(red:0.82,green:0.89,blue:0.75)
        let amber = Color(red:0.60-power*0.19,green:0.46-power*0.16,blue:0.13-power*0.05)
        let ramp = Array(" .:;+-=*#%@").map(String.init)
        let fontSize = max(4.5,scale*0.047)
        let green = BrewGlyph.make(ramp, size:fontSize, color:glass, context:context, displayScale:displayScale)
        let bright = BrewGlyph.make(ramp, size:fontSize, color:highlight, context:context, displayScale:displayScale)
        let teaGlyph = BrewGlyph.make(ramp, size:fontSize, color:amber, context:context, displayScale:displayScale)
        func line(_ a: CGPoint,_ b: CGPoint,step: Double = 2.4) -> [CGPoint] {
            let n = max(1,Int(hypot(b.x-a.x,b.y-a.y)/step))
            return (0...n).map { i in let t=Double(i)/Double(n); return CGPoint(x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t) }
        }
        func glyphLine(_ points: [CGPoint], opacity: Double, level: Int = 3) {
            context.opacity = opacity
            for p in points { context.draw(green[level],at:p) }
        }
        BrewGlassRenderer.draw(layer: .shadow, context: &context, size: size, variant: variant, time: time, displayScale:displayScale)
        BrewGlassRenderer.draw(layer: .back, context: &context, size: size, variant: variant, time: time, displayScale:displayScale)
        // The liquid is a separate optical volume. Glass lighting is rendered
        // independently, so brewing never dims the rim, handle or outer wall.
        let waterY = 0.38
        let left = project(-0.69,waterY,0), right = project(0.69,waterY,0)
        let bottomLeft = project(-0.58,-0.77,0), bottomRight = project(0.58,-0.77,0)
        var liquid = Path()
        // The back half of the waterline is the projection of a semicircle.
        // Two cubic arcs meet the same left/right points as the side walls.
        let waterRadius = 0.69, arcControl = 0.5522847498
        liquid.move(to:left)
        liquid.addCurve(to:project(0,waterY,-waterRadius),
                        control1:project(-waterRadius,waterY,-waterRadius*arcControl),
                        control2:project(-waterRadius*arcControl,waterY,-waterRadius))
        liquid.addCurve(to:right,
                        control1:project(waterRadius*arcControl,waterY,-waterRadius),
                        control2:project(waterRadius,waterY,-waterRadius*arcControl))
        liquid.addCurve(to:bottomRight,control1:project(0.70,-0.25,0),control2:project(0.69,-0.69,0))
        liquid.addQuadCurve(to:bottomLeft,control:project(0,-0.88,0))
        liquid.addCurve(to:left,control1:project(-0.69,-0.69,0),control2:project(-0.70,-0.25,0)); liquid.closeSubpath()

        // Beer–Lambert attenuation in a short cylindrical volume. The coloured
        // light surviving each depth is combined with the darker tea itself;
        // stronger tea absorbs progressively more, rather than fading glass.
        let absorption = 0.08 + 4.65 * pow(power, 1.65)
        func transmitted(_ depth: Double) -> Double { exp(-absorption * max(0,depth)) }
        func liquidColour(depth: Double) -> Color {
            let t = transmitted(depth)
            let warm = min(1,power*4)
            let clear = (r:0.20, g:0.27, b:0.20)
            let amber = (r:0.67, g:0.43, b:0.105)
            let dark = (r:0.035, g:0.020, b:0.008)
            return Color(red:dark.r+(clear.r*(1-warm)+amber.r*warm-dark.r)*t,
                         green:dark.g+(clear.g*(1-warm)+amber.g*warm-dark.g)*t,
                         blue:dark.b+(clear.b*(1-warm)+amber.b*warm-dark.b)*t)
        }
        context.opacity = 0.20 + 0.79 * min(1,power*2.7)
        context.fill(liquid,with:.linearGradient(Gradient(stops:[
            .init(color:liquidColour(depth:0.55),location:0),
            .init(color:liquidColour(depth:0.95),location:0.46),
            .init(color:liquidColour(depth:1.55),location:1)
        ]),startPoint:project(-0.4,waterY,0),endPoint:project(0.35,-0.78,0)))

        // Quiet horizontal caustics trace the curvature of the liquid volume.
        // These are coherent reflections, rather than random particles/noise.
        for band in 0..<8 {
            let y = waterY - 0.12 - Double(band)*0.135
            let half = 0.59 - max(0,-y-0.46)*0.14
            let phase = Double(band)*0.6 + time*0.25
            var points: [CGPoint] = []
            for i in 0...45 {
                let x = -half + Double(i)/45 * half*2
                let curve = 0.015*sin(Double(i)*0.28+phase)
                points.append(project(x,y+curve,0.12))
            }
            context.opacity = (0.10 + 0.16*transmitted(0.8)) * (0.5+0.5*sin(phase)*sin(phase))
            for (i,p) in points.enumerated() where i % 3 != 0 { context.draw(teaGlyph[1+i%3],at:p) }
        }

        // A fixed-height surface, with a bright meniscus and narrow, moving
        // reflected streaks. It does not rise as the tea gets stronger.
        let surface = project(0,waterY,0)
        let surfaceWidth = abs(right.x-left.x), surfaceHeight = scale*0.34
        let surfaceRect = CGRect(x:surface.x-surfaceWidth/2,y:surface.y-surfaceHeight/2,width:surfaceWidth,height:surfaceHeight)
        var surfacePath = Path(); surfacePath.addEllipse(in:surfaceRect)
        context.opacity = 0.22 + 0.34*min(1,power*2.7)
        context.fill(surfacePath,with:.linearGradient(Gradient(colors:[liquidColour(depth:1.55),liquidColour(depth:0.90),liquidColour(depth:0.45)]),startPoint:CGPoint(x:surfaceRect.midX,y:surfaceRect.minY),endPoint:CGPoint(x:surfaceRect.midX,y:surfaceRect.maxY)))

        // The meniscus catches light where it meets the glass. Broken arcs
        // distinguish the far and near edges without outlining a flat disk.
        for side in 0..<2 {
            for i in 0...64 {
                let t=Double(i)/64
                let angle = side == 0 ? .pi + t * .pi : t * .pi
                let edge = pow(abs(cos(angle)),1.6)
                let fade = sin(t * .pi)
                guard i % 8 < 5 else { continue }
                context.opacity = (side == 0 ? 0.18 : 0.26) * fade + 0.40 * edge * fade
                context.draw(edge > 0.55 ? bright[2] : green[1],at:project(0.68*cos(angle),waterY+0.008*edge,0.68*sin(angle)))
            }
        }
        // Curved short glints sit at different depths and drift with the
        // background ripple; taper their ends so they read as reflections.
        for streak in 0..<3 {
            let offset = -0.18 + Double(streak)*0.16
            for i in 0...28 {
                let t=Double(i)/28, x = -0.42+t*0.84
                let z = offset + 0.105*(1-pow(x/0.55,2)) + 0.024*sin(x*6+time*0.45+Double(streak))
                guard (i+streak*2)%7 < 5 else { continue }
                context.opacity=(0.24+0.13*transmitted(0.5))*sin(t * .pi)*(1-Double(streak)*0.12)
                context.draw(bright[1+(i+streak)%3],at:project(x,waterY+0.006,z))
            }
        }
        func bag(at point: CGPoint,angle: Double,opacity: Double,sizeFactor: Double = 1) {
            let paper=Color(red:0.83,green:0.72,blue:0.40)
            var layer=context
            layer.translateBy(x:point.x,y:point.y); layer.rotate(by:.radians(angle)); layer.opacity=opacity
            let w=scale*0.19*sizeFactor,h=scale*0.25*sizeFactor
            var outline=Path()
            outline.move(to:CGPoint(x:-w*0.5,y:-h*0.28)); outline.addLine(to:CGPoint(x:-w*0.23,y:-h*0.5))
            outline.addLine(to:CGPoint(x:w*0.23,y:-h*0.5)); outline.addLine(to:CGPoint(x:w*0.5,y:-h*0.28))
            outline.addLine(to:CGPoint(x:w*0.47,y:h*0.42))
            outline.addCurve(to:CGPoint(x:-w*0.47,y:h*0.42),control1:CGPoint(x:w*0.23,y:h*0.55),control2:CGPoint(x:-w*0.25,y:h*0.53))
            outline.closeSubpath()
            layer.fill(outline,with:.linearGradient(Gradient(colors:[paper.opacity(0.40),Color(red:0.32,green:0.22,blue:0.08).opacity(0.75)]),startPoint:CGPoint(x:0,y:-h*0.5),endPoint:CGPoint(x:0,y:h*0.5)))
            layer.stroke(outline,with:.color(paper),style:StrokeStyle(lineWidth:0.8,dash:[0.8,1.4]))
            let weave = BrewGlyph.make([":",";","+","."], size:fontSize, color:paper, context:layer, displayScale:displayScale)
            for row in 0..<8 { for col in 0..<6 {
                let fy = Double(row)/7, fx = (Double(col)-2.5)/6
                let bulge = sin(fy * .pi) * 0.025 * sin(Double(col)*2.1+Double(row))
                layer.opacity=opacity*(row>3 ? 0.90 : 0.68)
                layer.draw(weave[(row*3+col)%4],at:CGPoint(x:(fx+bulge)*w,y:(fy-0.40)*h))
            }}
            layer.opacity=opacity*0.78
            var seams=Path()
            seams.move(to:CGPoint(x:-w*0.43,y:-h*0.26)); seams.addLine(to:CGPoint(x:w*0.43,y:-h*0.26))
            seams.move(to:CGPoint(x:-w*0.39,y:-h*0.20)); seams.addLine(to:CGPoint(x:-w*0.39,y:h*0.40))
            seams.move(to:CGPoint(x:w*0.39,y:-h*0.20)); seams.addLine(to:CGPoint(x:w*0.39,y:h*0.40))
            layer.stroke(seams,with:.color(highlight),style:StrokeStyle(lineWidth:0.65,dash:[0.8,1.5]))
        }
        // A bounded deterministic pool evolves as taps accumulate. Distance to
        // the front wall controls attenuation, so far packets vanish first.
        let settled = max(0,taps-active.count)
        let capacity = max(min(3,settled),1 + Int(power*9))
        let count = min(10,min(settled,capacity))
        let generation = settled/10
        for i in 0..<count {
            let a=Double(i)*2.399 + Double(generation%13)*0.61
            let x=sin(a)*0.46, y = -0.48+Double((i*7+generation)%5)*0.13, z=cos(a)*0.40
            let depth = 0.35 + (0.40-z)/0.80*1.35
            let nearBlack = min(1,max(0,(1-power)*10))
            let darkTea = min(1,max(0,(power-0.45)/0.30))
            let visibility = 0.95 * transmitted(depth) * nearBlack * (1-0.25*darkTea)
            if visibility > 0.012 {
                bag(at:project(x,y,z),angle:sin(a*1.3)*0.42,opacity:visibility,sizeFactor:0.90+Double(i%3)*0.06)
            }
        }
        BrewGlassRenderer.draw(layer: .front, context: &context, size: size, variant: variant, time: time, displayScale:displayScale)
        func tag(top: CGPoint,end: CGPoint) {
            glyphLine(line(top,end),opacity:0.73,level:3)
            let w=scale*0.13,h=scale*0.15
            let rect=CGRect(x:end.x-w/2,y:end.y,width:w,height:h)
            context.opacity=0.93
            context.fill(Path(roundedRect:rect,cornerRadius:w*0.13),with:.color(Color(red:0.12,green:0.17,blue:0.12)))
            context.stroke(Path(roundedRect:rect,cornerRadius:w*0.13),with:.color(highlight),lineWidth:0.7)
            let c=CGPoint(x:rect.midX,y:rect.midY+h*0.14),r=w*0.27
            var leaf=Path();leaf.move(to:c);leaf.addQuadCurve(to:CGPoint(x:c.x-r,y:c.y-r),control:CGPoint(x:c.x-r,y:c.y+r*0.3));leaf.addQuadCurve(to:c,control:CGPoint(x:c.x,y:c.y-r));leaf.move(to:c);leaf.addQuadCurve(to:CGPoint(x:c.x+r,y:c.y-r),control:CGPoint(x:c.x,y:c.y-r));leaf.addQuadCurve(to:c,control:CGPoint(x:c.x+r,y:c.y+r*0.3))
            context.stroke(leaf,with:.color(highlight),lineWidth:0.8)
        }
        if taps>0 {
            for i in 0..<min(3,taps) {
                let x = -0.46+Double(i)*0.44
                tag(top:project(x,0.85,0.59),end:project(x+0.03*sin(time*0.6+Double(i)),0.29-Double(i%2)*0.20,0.77))
            }
        }
        for drop in active.suffix(12) {
            let age=date.timeIntervalSince(drop), seed=drop.timeIntervalSinceReferenceDate
            let x=sin(seed*17.3)*0.45
            let fall=min(1,age/0.36), sinking=max(0,min(1,(age-0.36)/0.58))
            // Start the bag low enough to keep its trailing tag in the scene.
            let y=1.02-0.64*fall*fall-0.53*sinking
            let p=project(x,y,0.22)
            let submerged = transmitted(0.65) * min(1,max(0,(1-power)*10))
            bag(at:p,angle:sin(seed)*0.25+fall*0.25,opacity:1-sinking*(1-submerged))
            tag(top:CGPoint(x:p.x,y:p.y-scale*0.12),end:CGPoint(x:p.x+scale*0.18,y:p.y-scale*(0.39-0.12*sinking)))
            if age>0.34 {
                let t=min(1,(age-0.34)/0.64), impact=project(x,waterY,0)
                // Two receding rings, drawn as reflected ASCII glints.
                for ring in 0..<2 {
                    let phase=max(0,t-Double(ring)*0.20)
                    let r=phase*scale*(ring == 0 ? 0.53 : 0.40)
                    guard r > 0 else { continue }
                    var wave=Path(); wave.addEllipse(in:CGRect(x:impact.x-r,y:impact.y-r*0.18,width:r*2,height:r*0.36))
                    context.opacity=(1-t)*(ring == 0 ? 0.78 : 0.48)
                    context.stroke(wave,with:.color(highlight),style:StrokeStyle(lineWidth:0.75,dash:[0.8,2.4]))
                }
                // Brief ballistic droplets, rather than a persistent halo.
                if t < 0.48 {
                    let flight=t/0.48
                    context.opacity=(1-flight)*0.90
                    for i in 0..<7 {
                        let direction=(Double(i)-3)/3
                        let dx=direction*scale*0.20*flight
                        let dy = -scale*(0.24*(1-abs(direction)*0.40)*flight-0.15*flight*flight)
                        context.draw(bright[2+i%3],at:CGPoint(x:impact.x+dx,y:impact.y+dy))
                    }
                }
            }
        }
        BrewGlassRenderer.draw(layer: .atmosphere, context: &context, size: size, variant: variant, time: time, displayScale:displayScale)
        // The small leaf remains a surface marking rather than a flat sticker.
        let center=project(0,-0.52,0.61),r=scale*0.10
        var logo=Path();logo.move(to:center);logo.addQuadCurve(to:CGPoint(x:center.x-r,y:center.y-r),control:CGPoint(x:center.x-r*1.2,y:center.y+r*0.3));logo.addQuadCurve(to:center,control:CGPoint(x:center.x,y:center.y-r));logo.move(to:center);logo.addQuadCurve(to:CGPoint(x:center.x+r,y:center.y-r),control:CGPoint(x:center.x,y:center.y-r));logo.addQuadCurve(to:center,control:CGPoint(x:center.x+r*1.2,y:center.y+r*0.3))
        context.opacity=0.85;context.stroke(logo,with:.color(highlight),style:StrokeStyle(lineWidth:1,dash:[1,1]))
    }
}

/// Decorative glyphs are vector outlines, not thousands of independent text
/// draws. Text draws enqueue accessibility annotations on the main thread even
/// for a Canvas; an animated cup can overwhelm input with their cleanup work.
private struct BrewGlyph {
    let path: CGPath
    let color: Color
    let image: GraphicsContext.ResolvedImage?

    private final class Atlas: NSObject {
        let paths: [CGPath]
        init(_ paths: [CGPath]) { self.paths = paths }
    }
    private static let cache: NSCache<NSString, Atlas> = {
        let cache = NSCache<NSString, Atlas>()
        cache.countLimit = 32
        return cache
    }()
    private final class RasterAtlas: NSObject {
        let images: [CGImage?]
        init(_ images: [CGImage?]) { self.images = images }
    }
    private static let rasters: NSCache<NSString, RasterAtlas> = {
        let cache = NSCache<NSString, RasterAtlas>()
        cache.totalCostLimit = 2 * 1024 * 1024
        cache.countLimit = 64
        return cache
    }()

    static func make(_ characters: [String], size: CGFloat, color: Color,
                     context: GraphicsContext, displayScale: CGFloat) -> [BrewGlyph] {
        let key = "\(size):\(characters.joined())" as NSString
        let atlas: Atlas
        if let saved = cache.object(forKey: key) {
            atlas = saved
        } else {
            #if canImport(UIKit)
            let systemFont = UIFont.monospacedSystemFont(ofSize:size, weight:.medium)
            #else
            let systemFont = NSFont.monospacedSystemFont(ofSize:size, weight:.medium)
            #endif
            let font = CTFontCreateWithName(systemFont.fontName as CFString, size, nil)
            let baseline = (CTFontGetAscent(font) - CTFontGetDescent(font)) / 2
            atlas = Atlas(characters.map { character in
                var code = character.utf16.first ?? 32
                var glyph: CGGlyph = 0
                CTFontGetGlyphsForCharacters(font, &code, &glyph, 1)
                var advance = CGSize.zero
                CTFontGetAdvancesForGlyphs(font, .horizontal, &glyph, &advance, 1)
                var transform = CGAffineTransform(a:1,b:0,c:0,d:-1,tx:-advance.width/2,ty:baseline)
                return CTFontCreatePathForGlyph(font, glyph, &transform) ?? CGMutablePath()
            })
            cache.setObject(atlas, forKey:key)
        }
        // Moving glyphs use texture quads as well. Re-tessellating hundreds of
        // tiny vector paths every frame costs much more than reusing an atlas.
        let pixelScale = min(3,max(1,displayScale))
        let fill = color.cgColor ?? CGColor(gray:1,alpha:1)
        let rasterKey = "\(key):\(pixelScale):\(fill.components ?? [])" as NSString
        let raster: RasterAtlas
        if let saved = rasters.object(forKey:rasterKey) {
            raster = saved
        } else {
            let width = Int(ceil(size*1.5*pixelScale)), height = Int(ceil(size*2*pixelScale))
            raster = RasterAtlas(atlas.paths.map { path in
                guard !path.isEmpty, let bitmap = CGContext(data:nil,width:width,height:height,
                    bitsPerComponent:8,bytesPerRow:0,space:CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
                bitmap.translateBy(x:CGFloat(width)/2,y:CGFloat(height)/2)
                bitmap.scaleBy(x:pixelScale,y:-pixelScale)
                bitmap.setFillColor(fill)
                bitmap.addPath(path); bitmap.fillPath()
                return bitmap.makeImage()
            })
            let cost = raster.images.compactMap { $0 }.reduce(0) { $0+$1.bytesPerRow*$1.height }
            rasters.setObject(raster,forKey:rasterKey,cost:cost)
        }
        return zip(atlas.paths,raster.images).map { path,image in
            BrewGlyph(path:path,color:color,image:image.map { context.resolve(Image(decorative:$0,scale:pixelScale)) })
        }
    }

    func draw(in context: CGContext, at point: CGPoint, opacity: Double) {
        guard !path.isEmpty else { return }
        context.saveGState()
        context.translateBy(x:point.x,y:point.y)
        context.setAlpha(opacity)
        context.setFillColor(color.cgColor ?? CGColor(gray:1,alpha:1))
        context.addPath(path)
        context.fillPath()
        context.restoreGState()
    }
}

private extension GraphicsContext {
    func draw(_ glyph: BrewGlyph, at point: CGPoint) {
        guard !glyph.path.isEmpty else { return }
        if let image = glyph.image { draw(image,at:point); return }
        var layer = self
        layer.translateBy(x:point.x,y:point.y)
        layer.fill(Path(glyph.path), with:.color(glyph.color))
    }
}


/// Fixed geometry and lighting for the glass. Its appearance is independent of
/// tea concentration; the scene paints liquid and bags between the two faces.
private enum BrewGlassRenderer {
    enum Layer { case shadow, back, front, atmosphere }

    private struct Sample {
        let point: CGPoint
        let level: Int
        let alpha: Double
        let highlight: Bool
    }
    private final class Geometry: NSObject {
        var back: [Sample] = []
        var front: [Sample] = []
        var handle: [Sample] = []
        var rim: [Sample] = []
        var base: [Sample] = []
    }
    private static let cache: NSCache<NSString, Geometry> = {
        let c = NSCache<NSString, Geometry>()
        c.countLimit = 12
        return c
    }()
    private final class Raster: NSObject {
        let image: CGImage
        init(_ image: CGImage) { self.image = image }
    }
    private static let rasters: NSCache<NSString, Raster> = {
        let cache = NSCache<NSString, Raster>()
        cache.totalCostLimit = 16 * 1024 * 1024
        cache.countLimit = 12
        return cache
    }()
    private static let widths = [1.0, 1.04, 0.96, 1.0, 1.05, 0.98]
    private static let heights = [1.0, 0.96, 1.04, 1.02, 1.04, 1.06]
    private static let ramp = Array(" .,:;!+*xo").map(String.init)

    static func draw(layer: Layer, context: inout GraphicsContext, size: CGSize, variant: Int, time: Double, displayScale: CGFloat) {
        let v = max(0, min(5, variant))
        let scale = min(size.width / 2.45, size.height / 2.48)
        guard scale > 0 else { return }
        let pixelScale = min(3,max(1,displayScale))
        let rasterKey = "\(layer):\(size.width):\(size.height):\(pixelScale):\(v)" as NSString
        let animated: Bool
        if case .atmosphere = layer { animated = true } else { animated = false }
        if !animated, let saved = rasters.object(forKey:rasterKey) {
            context.opacity = 1
            context.draw(Image(decorative:saved.image,scale:pixelScale),in:CGRect(origin:.zero,size:size))
            return
        }
        let bitmap: CGContext? = animated ? nil : CGContext(
            data:nil,width:Int(ceil(size.width*pixelScale)),height:Int(ceil(size.height*pixelScale)),
            bitsPerComponent:8,bytesPerRow:0,space:CGColorSpaceCreateDeviceRGB(),
            bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)
        bitmap?.translateBy(x:0,y:CGFloat(bitmap?.height ?? 0))
        bitmap?.scaleBy(x:pixelScale,y:-pixelScale)
        func finishRaster() {
            if let bitmap, let image = bitmap.makeImage() {
                rasters.setObject(Raster(image),forKey:rasterKey,cost:image.bytesPerRow*image.height)
                context.opacity = 1
                context.draw(Image(decorative:image,scale:pixelScale),in:CGRect(origin:.zero,size:size))
            }
            context.opacity = 1
        }
        let yaw = 0.18, tilt = 0.24
        func project(_ x: Double, _ y: Double, _ z: Double) -> CGPoint {
            let xr = x * widths[v] * cos(yaw) + z * sin(yaw)
            let zr = z * cos(yaw) - x * widths[v] * sin(yaw)
            return CGPoint(x: size.width * 0.43 + xr * scale,
                           y: size.height * 0.58 - (y * heights[v] - zr * tilt) * scale)
        }
        let green = Color(red: 0.678, green: 0.773, blue: 0.624) // #ADC59F
        let pale = Color(red: 0.816, green: 0.886, blue: 0.745) // #D0E2BE
        let fontSize = max(4.5, scale * 0.041)
        let darkGlyphs = BrewGlyph.make(ramp,size:fontSize,color:green,context:context,displayScale:displayScale)
        let brightGlyphs = BrewGlyph.make(ramp,size:fontSize,color:pale,context:context,displayScale:displayScale)
        let sx = max(2.9, scale * 0.034), sy = max(3.2, scale * 0.041)

        if case .shadow = layer {
            let origin = project(0, -0.91, 0)
            for row in -3...3 {
                for col in -32...32 where (col + row).isMultiple(of: 2) {
                    let x = Double(col) / 32, y = Double(row) / 3.5
                    let attenuation = max(0, 1 - x*x) * max(0, 1 - y*y)
                    let point = CGPoint(x:origin.x+Double(col)*sx,y:origin.y+Double(row)*sy)
                    if let bitmap {
                        darkGlyphs[1].draw(in:bitmap,at:point,opacity:0.22*attenuation)
                    } else {
                        context.opacity = 0.22 * attenuation
                        context.draw(darkGlyphs[1],at:point)
                    }
                }
            }
            finishRaster()
            return
        }
        if case .atmosphere = layer {
            // Fixed ribbons, with phase shifting through them: no random sparkle.
            for stream in 0..<3 {
                for row in 0..<29 {
                    let t = Double(row) / 28
                    let envelope = pow(sin(.pi * t), 0.75) * (1 - 0.20*t)
                    let drift = sin(t*7.1 + Double(stream)*1.6 + time*0.52)*0.058
                    let center = -0.36 + Double(stream)*0.32 + drift
                    let width = 0.018 + 0.038*sin(.pi*t)
                    for side in -1...1 {
                        let x = center + Double(side)*width
                        let p = project(x, 0.88 + t*0.57, -0.03)
                        context.opacity = envelope * (side == 0 ? 0.53 : 0.26)
                        context.draw(darkGlyphs[side == 0 ? 2 : 1], at: p)
                    }
                }
            }
            context.opacity = 1
            return
        }

        let key = "\(Int(size.width*10))-\(Int(size.height*10))-\(v)" as NSString
        let geometry: Geometry
        if let old = cache.object(forKey: key) {
            geometry = old
        } else {
            let built = Geometry()
            var layers = Array(repeating: [Int: Sample](), count: 5)
            func insert(_ p: CGPoint, _ light: Double, _ alpha: Double, _ layer: Int, _ highlight: Bool = false) {
                guard alpha > 0.055 else { return }
                let col = Int((p.x / sx).rounded()), row = Int((p.y / sy).rounded())
                let key = row * 10000 + col
                let level = max(1, min(9, Int((light * 8).rounded()) + 1))
                let sample = Sample(point: CGPoint(x: Double(col)*sx, y: Double(row)*sy),
                                    level: level, alpha: min(0.94, alpha), highlight: highlight || light > 0.68)
                if let old = layers[layer][key], old.alpha * Double(old.level) >= sample.alpha * Double(sample.level) { return }
                layers[layer][key] = sample
            }
            func bodyRadius(_ y: Double) -> Double {
                let t = min(1, max(0, (y + 0.78) / 0.19))
                return 0.60 + 0.13*sin(t * .pi / 2)
            }
            // Smooth analytic normals on each side of the glass wall. Edge light
            // is Schlick-like Fresnel; broad bands imitate reflected softboxes.
            for row in 0...124 {
                let y = -0.78 + Double(row)/124 * 1.63
                let r = bodyRadius(y)
                for col in 0..<360 {
                    let a = Double(col)/360 * 2 * .pi
                    let x = r*cos(a), z = r*sin(a)
                    let nx = cos(a)*cos(yaw) + sin(a)*sin(yaw)
                    let nz = sin(a)*cos(yaw) - cos(a)*sin(yaw)
                    let fresnel = pow(max(0, 1-abs(nz)), 2.7)
                    // Softboxes bend with the glass rather than forming rigid
                    // screen-space stripes. The silhouette stays unchanged.
                    let t = min(1, max(0, (y + 0.78) / 1.63))
                    let bend = sin(.pi * t)
                    let leftCenter = -0.74 + 0.10 * bend
                    let rightCenter = 0.83 - 0.07 * bend
                    let reflectionStrength = 0.5 + 0.5 * bend
                    let leftBand = exp(-pow((nx-leftCenter)/0.12,2)) * reflectionStrength
                    let rightBand = exp(-pow((nx-rightCenter)/0.085,2)) * reflectionStrength
                    let softbox = exp(-pow((nx+0.25)/0.14,2)) * 0.28
                    let diffuse = max(0, -nx*0.52 + nz*0.32 + 0.25)
                    let isBack = nz < 0
                    let light = min(1, 0.07 + 0.54*fresnel + 0.30*leftBand + 0.33*rightBand + softbox + 0.18*diffuse)
                    // Mostly clear in front; reflections form coherent bands,
                    // not random marks spread over the transparent center.
                    let strength = isBack ? (0.055 + 0.20*fresnel + 0.10*leftBand) :
                        (0.025 + 0.62*fresnel + 0.34*leftBand + 0.31*rightBand + 0.13*softbox)
                    insert(project(x,y,z), light, strength, isBack ? 0 : 1)
                }
            }
            // An elliptical solid glass tube, shaded around its circumference.
            for arc in 0...220 {
                let a = -.pi/2 + Double(arc)/220 * .pi
                for ring in 0..<48 {
                    let b = Double(ring)/48 * 2 * .pi
                    let tube = 0.075*cos(b)
                    let x = 0.70 + (0.40+tube)*cos(a)
                    let y = -0.02 + (0.53+tube)*sin(a)
                    let z = 0.075*sin(b)
                    let facing = abs(sin(b))
                    let fresnel = pow(1-facing, 2)
                    let light = min(1, 0.22 + 0.38*fresnel + 0.27*max(0,cos(a)*cos(b)) + 0.25*max(0,sin(a)*cos(b)))
                    insert(project(x,y,z), light, 0.19 + 0.55*light, 2)
                }
            }
            // Concentric rings create thickness and near/far highlights on lip.
            for ring in 0...14 {
                let r = 0.672 + Double(ring)*0.0048
                let y = 0.842 + 0.014*sin(Double(ring)/14 * .pi)
                for col in 0..<360 {
                    let a = Double(col)/360 * 2 * .pi
                    // Directional, smoothly varying highlights on both edges of the glass lip.
                    let light = 0.31 + 0.22 * max(0, -cos(a)) + 0.19 * max(0, sin(a))
                        + 0.11 * pow(abs(cos(a)), 3) + (ring == 0 || ring == 14 ? 0.08 : 0)
                    insert(project(r*cos(a),y,r*sin(a)), light, 0.42 + 0.38*light, 3, true)
                }
            }
            // Bottom has real thickness: stacked ellipses and a broad reflected
            // lower band, independently illuminated from the liquid above it.
            for row in 0...14 {
                let y = -0.77 - Double(row)*0.008
                let r = 0.60 - Double(row)*0.0012
                for col in 0..<300 {
                    let a = Double(col)/300 * 2 * .pi
                    let nz = sin(a)*cos(yaw)-cos(a)*sin(yaw)
                    let edge = pow(1-abs(nz),2)
                    let light = 0.32 + 0.43*edge + 0.22*max(0,-cos(a))
                    insert(project(r*cos(a),y,r*sin(a)), light, 0.28+0.43*light, 4)
                }
            }
            built.back = Array(layers[0].values); built.front = Array(layers[1].values)
            built.handle = Array(layers[2].values); built.rim = Array(layers[3].values)
            built.base = Array(layers[4].values)
            cache.setObject(built, forKey: key)
            geometry = built
        }
        func paint(_ cells: [Sample]) {
            for sample in cells {
                let glyph = sample.highlight ? brightGlyphs[sample.level] : darkGlyphs[sample.level]
                if let bitmap {
                    glyph.draw(in:bitmap,at:sample.point,opacity:sample.alpha)
                } else {
                    context.opacity = sample.alpha
                    context.draw(glyph,at:sample.point)
                }
            }
        }
        if case .back = layer {
            paint(geometry.handle)
            paint(geometry.back)
        } else if case .front = layer {
            paint(geometry.front)
            paint(geometry.base)
            paint(geometry.rim)
        }
        finishRaster()
    }
}
