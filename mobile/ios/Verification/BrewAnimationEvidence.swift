import SwiftUI
import AppKit
import AVFoundation
import CoreVideo

// This executable is only built by the verification script. The in-memory API
// accepts synthetic taps; it never contacts a server or uses saved credentials.
private actor EvidenceAPI: BrewAPI {
    private var data: [String: Any]
    init(data: [String: Any]) { self.data = data }
    private func decoded<T: Decodable>(_ type: T.Type, _ object: Any) throws -> T {
        let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(type, from: JSONSerialization.data(withJSONObject: object))
    }
    func guest(installation: UUID, secret: String) async throws -> BrewGuestReply {
        .init(token: "synthetic-preview-token-only", owner: "guest_synthetic_preview_only", expiresAt: "2099-01-01T00:00:00Z")
    }
    func state(token: String) async throws -> BrewState { try decoded(BrewState.self, data) }
    func beginTaps(token: String) async throws -> BrewTapSession {
        .init(sessionId: "bts_" + String(repeating: "a", count: 24), serverTime: data["server_time"] as! String, expiresAt: "2099-01-01T00:00:00Z")
    }
    func taps(token: String, batch: BrewBatch) async throws -> BrewTapReply {
        let count = batch.events.count
        let taps = min(2700, (data["daily_taps"] as! Int) + count)
        data["daily_taps"] = taps
        data["balance_seconds"] = (data["balance_seconds"] as! Int) + count
        data["tea_strength"] = Double(taps) * 100.0 / 2700.0
        return try decoded(BrewTapReply.self, ["accepted": count, "credited_seconds": count, "state": data])
    }
    func merge(token: String, guest: String) async throws { throw BrewIssue.network }
}
private final class EvidenceStore: BrewIdentityStore {
    var value: BrewLocalIdentity?
    func load() throws -> BrewLocalIdentity? { value }
    func save(_ value: BrewLocalIdentity) throws { self.value = value }
    func clear() throws { value = nil }
}
private final class EvidenceRouterStore: RouterCredentialStore {
    func load() throws -> RouterCredential? { nil }
    func save(_ value: RouterCredential) throws {}
    func clear() throws {}
}
private enum EvidenceError: Error { case bitmap, png, movie, event, noTap, noCredit, noBuffer }
private final class EvidenceWindow: NSWindow { override var canBecomeKey: Bool { true } }

@main @MainActor
struct BrewAnimationEvidence {
    static func main() async throws {
        guard CommandLine.arguments.count == 3 || (CommandLine.arguments.count == 4 && CommandLine.arguments[3] == "--tap-rate") else {
            fatalError("Usage: evidence <state.json> <output-directory> [--tap-rate]")
        }
        let input = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
        guard let data = try JSONSerialization.jsonObject(with: input) as? [String: Any] else { throw EvidenceError.bitmap }
        let output = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
        try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
        let brew = BrewModel(api: EvidenceAPI(data: data), store: EvidenceStore())
        await brew.synchronize(accountToken: nil)
        guard brew.canTap else { throw EvidenceError.noTap }
        let suite = "app.teavpn.brew.evidence." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let model = AppModel(preferences: DefaultsSettingsRepository(defaults: defaults), demoRepository: OfflineDemoRepository(defaults: defaults),
            routerAccount: RouterAccountModel(store: EvidenceRouterStore()), brew: brew)
        model.tab = .brew
        let app = NSApplication.shared; app.setActivationPolicy(.prohibited)
        let view = TeaScaffold { BrewScreen() }
            .environmentObject(model).environmentObject(model.brew).environmentObject(model.nativeAccount)
            .environmentObject(model.routerAccount).environmentObject(model.phoneVPN)
            .environment(\.tea, TeaPalette.dark).environment(\.colorScheme, .dark)
            .environment(\.scenePhase, .active).frame(width: 390, height: 844)
        let host = NSHostingView(rootView: view)
        let window = EvidenceWindow(contentRect: NSRect(x: -10000, y: 0, width: 390, height: 844), styleMask: [.borderless], backing: .buffered, defer: false)
        window.contentView = host; window.makeKeyAndOrderFront(nil); host.layoutSubtreeIfNeeded()
        try await Task.sleep(nanoseconds: 900_000_000)
        if CommandLine.arguments.count == 4 {
            try await checkTapRate(window: window, brew: brew, initialTaps: data["daily_taps"] as! Int, output: output)
            window.orderOut(nil)
            return
        }
        let movie = output.appendingPathComponent("fast-taps-synthetic.mov")
        try? FileManager.default.removeItem(at: movie)
        let writer = try AVAssetWriter(outputURL: movie, fileType: .mov)
        let inputWriter = AVAssetWriterInput(mediaType: .video, outputSettings: [AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: 390, AVVideoHeightKey: 844])
        inputWriter.expectsMediaDataInRealTime = false
        let adapter = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: inputWriter, sourcePixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32ARGB,
            kCVPixelBufferWidthKey as String: 390, kCVPixelBufferHeightKey as String: 844,
            kCVPixelBufferCGImageCompatibilityKey as String: true, kCVPixelBufferCGBitmapContextCompatibilityKey as String: true])
        guard writer.canAdd(inputWriter) else { throw EvidenceError.movie }
        writer.add(inputWriter)
        guard writer.startWriting() else { if let error = writer.error { throw error }; throw EvidenceError.movie }
        writer.startSession(atSourceTime: .zero)
        let start = ProcessInfo.processInfo.systemUptime
        var firstTap = false, rapidTaps = 0, frames = 0, falling = false, credit = false
        var rapidTimes: [Double] = []
        while true {
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            if elapsed >= 4.8 && rapidTaps == 8 && (brew.state?.dailyTaps ?? 0) >= (data["daily_taps"] as! Int) + 9 { break }
            if elapsed > 12 { break }
            if !firstTap && elapsed >= 0.25 {
                try clickCup(window); firstTap = true
            }
            if rapidTaps < 8 && elapsed >= 2.0 + Double(rapidTaps) * 0.14 {
                try clickCup(window); rapidTimes.append(ProcessInfo.processInfo.systemUptime - start); rapidTaps += 1
            }
            host.layoutSubtreeIfNeeded()
            guard let bitmap = host.bitmapImageRepForCachingDisplay(in: host.bounds) else { throw EvidenceError.bitmap }
            host.cacheDisplay(in: host.bounds, to: bitmap)
            if firstTap && !falling && brew.pendingCount > 0 && elapsed < 0.62 {
                try save(bitmap, output.appendingPathComponent("falling-synthetic.png")); falling = true
            }
            if !credit && brew.creditedSeconds == 1 {
                // Let the view's onChange and transition commit before capturing.
                try await Task.sleep(nanoseconds: 150_000_000)
                host.cacheDisplay(in: host.bounds, to: bitmap)
                try save(bitmap, output.appendingPathComponent("credit-plus-one-synthetic.png")); credit = true
            }
            if inputWriter.isReadyForMoreMediaData {
                guard let image = bitmap.cgImage, let pool = adapter.pixelBufferPool else { throw EvidenceError.noBuffer }
                var buffer: CVPixelBuffer?
                guard CVPixelBufferPoolCreatePixelBuffer(nil, pool, &buffer) == kCVReturnSuccess, let buffer else { throw EvidenceError.noBuffer }
                CVPixelBufferLockBaseAddress(buffer, [])
                guard let context = CGContext(data: CVPixelBufferGetBaseAddress(buffer), width: 390, height: 844, bitsPerComponent: 8,
                    bytesPerRow: CVPixelBufferGetBytesPerRow(buffer), space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue) else { throw EvidenceError.noBuffer }
                context.draw(image, in: CGRect(x: 0, y: 0, width: 390, height: 844))
                CVPixelBufferUnlockBaseAddress(buffer, [])
                let timestamp = CMTime(seconds: ProcessInfo.processInfo.systemUptime - start, preferredTimescale: 600)
                guard adapter.append(buffer, withPresentationTime: timestamp) else { if let error = writer.error { throw error }; throw EvidenceError.movie }
                frames += 1
            }
            try await Task.sleep(nanoseconds: 33_333_333)
        }
        inputWriter.markAsFinished()
        await writer.finishWriting()
        guard writer.status == .completed else { if let error = writer.error { throw error }; throw EvidenceError.movie }
        guard falling else { throw EvidenceError.noTap }
        guard credit else { throw EvidenceError.noCredit }
        guard (brew.state?.dailyTaps ?? 0) >= (data["daily_taps"] as! Int) + 9 else { throw EvidenceError.noTap }
        let intervals = zip(rapidTimes.dropFirst(), rapidTimes).map { $0.0 - $0.1 }
        let report: [String: Any] = ["frame_count": frames, "recording_seconds": ProcessInfo.processInfo.systemUptime - start,
            "rapid_tap_offsets_seconds": rapidTimes, "rapid_tap_intervals_seconds": intervals,
            "rapid_series_seconds": (rapidTimes.last ?? 0) - (rapidTimes.first ?? 0),
            "confirmed_synthetic_taps": (brew.state?.dailyTaps ?? 0) - (data["daily_taps"] as! Int)]
        let reportData = try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
        try reportData.write(to: output.appendingPathComponent("timing-synthetic.json"))
        print("Synthetic BrewScreen: 1 isolated tap + 8 attempted rapid taps, \(frames) frames; 8-tap span \(String(format: "%.3f", (rapidTimes.last ?? 0) - (rapidTimes.first ?? 0))) s. Not a device performance test.")
        window.orderOut(nil)
    }
    private static func checkTapRate(window: NSWindow, brew: BrewModel, initialTaps: Int, output: URL) async throws {
        let start = ProcessInfo.processInfo.systemUptime
        var tapTimes: [Double] = []
        for index in 0..<8 {
            let wait = start + Double(index) * 0.125 - ProcessInfo.processInfo.systemUptime
            if wait > 0 { try await Task.sleep(nanoseconds: UInt64(wait * 1_000_000_000)) }
            try clickCup(window)
            tapTimes.append(ProcessInfo.processInfo.systemUptime - start)
        }
        let deadline = ProcessInfo.processInfo.systemUptime + 3.0
        while (brew.state?.dailyTaps ?? 0) < initialTaps + 8 && ProcessInfo.processInfo.systemUptime < deadline {
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        let intervals = zip(tapTimes.dropFirst(), tapTimes).map { $0.0 - $0.1 }
        let span = (tapTimes.last ?? 0) - (tapTimes.first ?? 0)
        let confirmed = (brew.state?.dailyTaps ?? 0) - initialTaps
        let report: [String: Any] = ["attempted_taps": tapTimes.count, "confirmed_synthetic_taps": confirmed,
            "tap_offsets_seconds": tapTimes, "tap_intervals_seconds": intervals, "series_span_seconds": span,
            "eight_within_one_second": tapTimes.count == 8 && span < 1.0, "screenshots_or_video_recorded": false,
            "environment": "macOS SwiftUI BrewScreen with synthetic in-memory API; not a device performance test"]
        try JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys])
            .write(to: output.appendingPathComponent("tap-rate-synthetic.json"))
        print("Synthetic BrewScreen tap rate: \(confirmed) confirmed of \(tapTimes.count), span \(String(format: "%.3f", span)) s.")
        guard confirmed == 8 && tapTimes.count == 8 && span < 1 else { throw EvidenceError.noTap }
    }
    private static func clickCup(_ window: NSWindow) throws {
        // The middle of the cup is intentionally used, away from adjacent controls.
        let location = NSPoint(x: 195, y: 520)
        for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
            guard let event = NSEvent.mouseEvent(with: type, location: location, modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime,
                windowNumber: window.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: type == .leftMouseDown ? 1 : 0) else { throw EvidenceError.event }
            window.sendEvent(event)
        }
    }
    private static func save(_ bitmap: NSBitmapImageRep, _ destination: URL) throws {
        guard let data = bitmap.representation(using: .png, properties: [:]) else { throw EvidenceError.png }
        try data.write(to: destination)
    }
}
