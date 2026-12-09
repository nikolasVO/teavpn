import SwiftUI
import AppKit

private struct PreviewAPI:BrewAPI {
    let value:BrewState
    func guest(installation:UUID,secret:String) async throws -> BrewGuestReply { .init(token:"synthetic-preview-token-only",owner:value.owner,expiresAt:"2099-01-01T00:00:00Z") }
    func state(token:String) async throws -> BrewState { value }
    func beginTaps(token:String) async throws -> BrewTapSession { .init(sessionId:"bts_"+String(repeating:"a",count:24),serverTime:value.serverTime,expiresAt:"2099-01-01T00:00:00Z") }
    func taps(token:String,batch:BrewBatch) async throws -> BrewTapReply { throw BrewIssue.network }
    func merge(token:String,guest:String) async throws { throw BrewIssue.network }
}
private final class PreviewBrewStore:BrewIdentityStore {
    var value:BrewLocalIdentity?
    func load() throws -> BrewLocalIdentity? { value }
    func save(_ value:BrewLocalIdentity) throws { self.value=value }
    func clear() throws { value=nil }
}
private final class PreviewRouterStore:RouterCredentialStore {
    func load() throws -> RouterCredential? { nil }
    func save(_ value:RouterCredential) throws {}
    func clear() throws {}
}

@main @MainActor
struct BrewRenderPreview {
    static func main() async throws {
        guard CommandLine.arguments.count==3 else { fatalError("Usage: preview <synthetic-state.json> <output.png>") }
        let decoder=JSONDecoder();decoder.keyDecodingStrategy = .convertFromSnakeCase
        let state=try decoder.decode(BrewState.self,from:Data(contentsOf:URL(fileURLWithPath:CommandLine.arguments[1])))
        let brew=BrewModel(api:PreviewAPI(value:state),store:PreviewBrewStore())
        await brew.synchronize(accountToken:nil)
        let suite="app.teavpn.brew.render."+UUID().uuidString
        let defaults=UserDefaults(suiteName:suite)!
        defer { defaults.removePersistentDomain(forName:suite) }
        let model=AppModel(preferences:DefaultsSettingsRepository(defaults:defaults),demoRepository:OfflineDemoRepository(defaults:defaults),
            routerAccount:RouterAccountModel(store:PreviewRouterStore()),brew:brew)
        model.tab = .brew
        render(model:model,output:CommandLine.arguments[2])
    }
    static func render(model:AppModel,output:String) {
        let app=NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let view=TeaScaffold { BrewScreen() }
            .environmentObject(model).environmentObject(model.brew).environmentObject(model.nativeAccount)
            .environmentObject(model.routerAccount).environmentObject(model.phoneVPN)
            .environment(\.tea,TeaPalette.dark).environment(\.colorScheme,.dark)
            .frame(width:390,height:844)
        let host=NSHostingView(rootView:view)
        let window=NSWindow(contentRect:NSRect(x:-10000,y:0,width:390,height:844),styleMask:[.borderless],backing:.buffered,defer:false)
        window.contentView=host
        window.orderFront(nil)
        host.layoutSubtreeIfNeeded()
        RunLoop.current.run(until:Date().addingTimeInterval(0.7))
        guard let bitmap=host.bitmapImageRepForCachingDisplay(in:host.bounds) else { fatalError("Cannot render preview") }
        host.cacheDisplay(in:host.bounds,to:bitmap)
        guard let png=bitmap.representation(using:.png,properties:[:]) else { fatalError("Cannot encode preview") }
        do { try png.write(to:URL(fileURLWithPath:output)) } catch { fatalError("Cannot write preview") }
        window.orderOut(nil)
        print("Rendered macOS SwiftUI preview with synthetic data (not an iPhone screenshot): "+output)
    }
}
