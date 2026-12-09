import SwiftUI
#if os(iOS)
import UIKit
#endif

struct BrewScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var brew: BrewModel
    @EnvironmentObject private var vpn: PhoneVPNModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.accessibilityReduceMotion) private var reducedMotion
    @State private var drops: [Date] = []
    @State private var panel: BrewPanel?
    @State private var consent = false
    @State private var connectAfterConsent = false
    @State private var showCredit=false
    @State private var creditRise=false
    @State private var cupPressed=false
    @State private var creditTask:Task<Void,Never>?
    @State private var pressTask:Task<Void,Never>?
    @AppStorage("phoneVPN.dataDisclosureAccepted.v2") private var acceptedDisclosure = false
    enum BrewPanel: String, Identifiable { case calendar, league, collection, information, notifications; var id:String { rawValue } }
    var body: some View {
        ScreenBody(spacing:12) {
            HStack(spacing:12) {
                Image(systemName:"hourglass").font(.system(size:24,weight:.light)).foregroundStyle(c.accentText)
                VStack(alignment:.leading,spacing:4) {
                    TeaText(model.t("Накоплено бесплатного VPN", "Free VPN balance"),size:11).foregroundStyle(c.muted)
                    Text(brew.state.map { BrewState.duration($0.balanceSeconds) } ?? "—").font(.system(size:18,weight:.semibold,design:.monospaced)).foregroundStyle(Color(hex:0xE1E7DF)).lineLimit(1).minimumScaleFactor(0.7)
                        .accessibilityIdentifier("brew.balance")
                }
                Spacer(minLength:0)
                Button { panel = .information } label: { Image(systemName:"info.circle").frame(width:44,height:44) }
                    .accessibilityLabel(model.t("Условия бесплатного VPN", "Free VPN terms"))
            }.padding(12).terminalBorder(dashed:false)
            if let message=brew.issue {
                InfoCard(title:model.t("Не удалось обновить заварку", "Could not update your brew"),message:message,warning:true)
                TeaButton(title:model.t("ПОВТОРИТЬ ПОДКЛЮЧЕНИЕ", "TRY AGAIN"),kind:.secondary,busy:brew.loading) {
                    Task { await brew.synchronize(accountToken:model.routerAccount.credential?.token) }
                }
            }
            VStack(spacing:3) {
                TeaText("+\(brew.state?.secondsPerTap ?? 1) " + model.t("сек за тап", "sec per tap"),size:12)
                    .foregroundStyle(c.accentText).padding(.horizontal,12).padding(.vertical,4)
                    .overlay(RoundedRectangle(cornerRadius:5).stroke(c.accentText.opacity(0.45),style:StrokeStyle(lineWidth:0.7,dash:[3,3])))
                TeaText(model.t("Каждый тап добавляет пакетик чая", "Every tap adds a tea bag"),size:11).foregroundStyle(c.muted)
                Button {
                    if brew.state == nil {
                        Task { await brew.synchronize(accountToken:model.routerAccount.credential?.token) }
                    }
                    if brew.tap() {
                        drops.append(Date()); drops=Array(drops.suffix(12))
                        if !reducedMotion {
                            pressTask?.cancel()
                            withAnimation(.easeOut(duration:0.08)) { cupPressed=true }
                            pressTask=Task {
                                do { try await Task.sleep(nanoseconds:90_000_000) } catch { return }
                                withAnimation(.easeOut(duration:0.12)) { cupPressed=false }
                            }
                        }
                        #if os(iOS)
                        if brew.state?.haptics == true { UIImpactFeedbackGenerator(style:.light).impactOccurred(intensity:0.45) }
                        #endif
                    }
                } label: {
                    AsciiBrewCup(strength:brew.state?.teaStrength ?? 0,taps:(brew.state?.dailyTaps ?? 0)+brew.pendingCount,cup:brew.state?.selectedCup ?? "TEA BASIC",drops:drops)
                        .frame(height:330).scaleEffect(cupPressed ? 0.985 : 1).contentShape(Rectangle())
                        .overlay(alignment:.topLeading) { TeaText("+",size:10).foregroundStyle(c.accentText.opacity(0.25)).padding(.top,12).allowsHitTesting(false) }
                        .overlay(alignment:.topTrailing) { TeaText("+",size:10).foregroundStyle(c.accentText.opacity(0.25)).padding(.top,12).allowsHitTesting(false) }
                        .overlay(alignment:.top) {
                            if showCredit {
                                TeaText("+\(brew.creditedSeconds) " + model.t("сек", "sec"),size:18,weight:.semibold)
                                    .foregroundStyle(Color(hex:0xD0E2BE)).padding(.top,38)
                                    .offset(y:creditRise ? -18 : 0).opacity(creditRise ? 0 : 1)
                                    .allowsHitTesting(false)
                            }
                        }
                }.buttonStyle(BrewCupButtonStyle()).disabled(brew.loading || (brew.state != nil && !brew.canTap)).accessibilityElement(children:.ignore).accessibilityIdentifier("brew.cup")
                    .accessibilityAddTraits(.isButton)
                    .accessibilityLabel(model.t("Заварить чай", "Brew tea"))
                    .accessibilityValue("\(brew.state?.dailyTaps ?? 0) / \(brew.state?.dailyTapLimit ?? 2700)")
                HStack {
                    Button { panel = .calendar } label: { Image(systemName:"calendar").frame(width:44,height:44).terminalBorder(dashed:false) }
                        .accessibilityLabel("DAILY BREW").accessibilityIdentifier("brew.calendar")
                    Spacer()
                    VStack(spacing:3) {
                        Image(systemName:"chevron.up").font(.system(size:11,weight:.medium))
                        TeaText(brew.pendingCount>0 ? "+\(brew.pendingCount) · " + model.t("подтверждаем…", "confirming…") : model.t("Тапай по кружке", "Tap the cup"),size:11)
                    }.foregroundStyle(c.muted)
                    Spacer()
                    Button { panel = .league } label: { Image(systemName:"trophy").frame(width:44,height:44).terminalBorder(dashed:false) }
                        .accessibilityLabel("TEA LEAGUE").accessibilityIdentifier("brew.league")
                }.foregroundStyle(c.accentText)
            }
            HStack {
                Button { panel = .collection } label: {
                    HStack(spacing:6) { Image(systemName:"cup.and.saucer"); TeaText(brew.state?.selectedCup ?? "TEA BASIC",size:11) }
                }.accessibilityLabel(model.t("Коллекция кружек", "Cup collection"))
                Spacer()
                Button { panel = .notifications } label: { Image(systemName:"bell").frame(width:44,height:44) }
                    .accessibilityLabel(model.t("Награды и уведомления", "Rewards and notifications"))
            }.foregroundStyle(c.accentText)
            VStack(alignment:.leading,spacing:12) {
                HStack { TeaText("TEA STRENGTH",size:12); Spacer(); TeaText(String(format:"%.0f%%",brew.state?.teaStrength ?? 0),size:15) }
                BrewStrengthBar(value:(brew.state?.teaStrength ?? 0)/100)
                HStack {
                    TeaText("\(brew.state?.dailyTaps ?? 0) / \(brew.state?.dailyTapLimit ?? 2700)",size:12)
                    Spacer()
                    TeaText(model.t("Осталось: ", "Remaining: ")+"\(max(0,(brew.state?.dailyTapLimit ?? 2700)-(brew.state?.dailyTaps ?? 0)))",size:12)
                }.foregroundStyle(c.muted)
                if let reset=(brew.state?.resetAt).flatMap(NativeAccountHTTPClient.date) {
                    HStack { TeaText("RESET /",size:11); Text(reset,style:.timer).font(.system(.caption,design:.monospaced)); Spacer(); TeaText("00:00 МСК",size:11) }.foregroundStyle(c.muted)
                }
                if let state=brew.state,state.dailyTaps>=state.dailyTapLimit {
                    TeaText(model.t("Чай слишком крепкий. Продолжим завтра_", "Tea is too strong. Back tomorrow_"),size:13).foregroundStyle(c.accentText)
                    TeaText("[ BREW COMPLETE / 100% ]",size:11).foregroundStyle(c.muted)
                }
                if let state=brew.state,state.balanceSeconds>=state.balanceLimitSeconds {
                    TeaText(model.t("Баланс заполнен: время не начисляется, очки и задания продолжают учитываться.", "Balance is full: taps still count for points and tasks, but do not add time."),size:12).foregroundStyle(c.warning)
                }
            }.padding(16).terminalBorder(dashed:false)
            TeaButton(title:vpn.active ? model.t("ОТКЛЮЧИТЬ VPN", "DISCONNECT VPN") : paid ? model.t("ПОДКЛЮЧИТЬ ПО ПОДПИСКЕ", "CONNECT WITH SUBSCRIPTION") : model.t("ИСПОЛЬЗОВАТЬ VPN · АВТО", "USE VPN · AUTO"),busy:vpn.busy) {
                if vpn.active { vpn.disconnect(); Task { await stopFree() } }
                else if !acceptedDisclosure { consent=true }
                else { connect() }
            }.disabled(vpn.busy || (!vpn.active && (paid ? account.chosenServer == nil : !brew.canConnect)))
                .accessibilityIdentifier("brew.connect")
            if vpn.busy {
                TeaButton(title:model.t("ОТМЕНИТЬ", "CANCEL"),kind:.secondary) { vpn.disconnect(clearSession:true) }
            }
            TeaText(paid ? model.t("Действует подписка — игровое время сохраняется", "Subscription active — game time is preserved") : "[ AUTO / KG ] · "+model.t("Бесплатное подключение", "Free connection"),size:11).foregroundStyle(c.muted)
                .frame(maxWidth:.infinity)
            if let state=brew.state,!state.freeConnectionsEnabled,!paid {
                TeaText(model.t("Новые бесплатные подключения приостановлены. Накопленное время сохраняется.", "New free connections are paused. Your earned time is preserved."),size:12).foregroundStyle(c.muted)
            }
            if brew.state?.enabled == false {
                TeaText(model.t("Заваривание временно приостановлено", "Brewing is temporarily paused"),size:12).foregroundStyle(c.muted)
            }
            if brew.state == nil && brew.issue == nil {
                TeaButton(title:model.t("ЗАГРУЗИТЬ КРУЖКУ", "LOAD YOUR CUP"),kind:.secondary,busy:brew.loading) {
                    Task { await brew.synchronize(accountToken:model.routerAccount.credential?.token) }
                }
            }
            if brew.guest {
                TeaButton(title:model.t("СОХРАНИТЬ ПРОГРЕСС", "SAVE PROGRESS"),kind:.secondary) { model.navigate(.authentication) }
                TeaText(model.t("Без входа прогресс привязан к этому устройству. После удаления приложения восстановление не гарантируется.", "Without sign-in your progress belongs to this device. Recovery after deleting the app is not guaranteed."),size:11).foregroundStyle(c.muted)
            }
            VStack(alignment:.leading,spacing:12) {
                TeaText("DAILY TASKS_",size:17).foregroundStyle(c.accentText)
                ForEach(brew.state?.tasks ?? []) { task in
                    VStack(alignment:.leading,spacing:6) {
                        HStack { TeaText(task.title,size:13); Spacer(); TeaText(task.completed ? "[ ✓ ]" : "+\(task.points)",size:12).foregroundStyle(c.accentText) }
                        ProgressView(value:Double(task.progress),total:Double(max(1,task.target))).tint(c.accent)
                        TeaText("\(task.progress) / \(task.target)"+(task.metric == "vpn_seconds" ? " сек VPN" : " тапов"),size:11).foregroundStyle(c.muted)
                    }
                }
                TeaText(model.t("Награды за задания начисляются автоматически. Покупки не дают турнирных очков.", "Task rewards are awarded automatically. Purchases never earn league points."),size:11).foregroundStyle(c.muted)
            }.padding(16).terminalBorder(dashed:false)
            InfoCard(title:model.t("Чай с другом", "Tea with a friend"),message:"+\(brew.state?.referrals.points ?? 500) "+model.t("очков за нового приглашённого с активностью в 3 разных дня. До 5 наград за сезон.", "points for a new invitee active on 3 different days. Up to 5 rewards per season.")+"\n\(brew.state?.referrals.awarded ?? 0) / \(brew.state?.referrals.seasonLimit ?? 5)")
            TeaButton(title:model.t("ПРИГЛАШЕНИЯ", "INVITATIONS"),kind:.secondary) { panel = .information }
        }
        // Keep scroll content inside the area above the persistent tab bar.
        // The extra safe-area padding leaves room for controls near its edge.
        .safeAreaPadding(.bottom, 12)
        .clipped()
        .accessibilityIdentifier("brew.scroll")
        .buttonStyle(.plain)
        .environment(\.tea,TeaPalette.dark).preferredColorScheme(.dark)
        .refreshable { await brew.synchronize(accountToken:model.routerAccount.credential?.token) }
        .sheet(item:$panel) { panel in BrewDetailsScreen(panel:panel) }
        .onChange(of:scenePhase) { _,phase in
            Task { if phase == .active { await brew.synchronize(accountToken:model.routerAccount.credential?.token) } else { await brew.flush() } }
        }
        .onDisappear { creditTask?.cancel(); pressTask?.cancel(); cupPressed=false; Task { await brew.flush() } }
        .onChange(of:brew.state?.dailyTaps) { old,new in
            if let old,let new,new<old { drops=[] }
            guard let old,let new,new>old,brew.creditedSeconds>0 else { return }
            creditTask?.cancel()
            showCredit=true; creditRise=false
            creditTask=Task {
                do { try await Task.sleep(nanoseconds:50_000_000) } catch { return }
                if !reducedMotion {
                    withAnimation(.easeOut(duration:0.70)) { creditRise=true }
                }
                do { try await Task.sleep(nanoseconds:700_000_000) } catch { return }
                showCredit=false
            }
        }
        .task {
            if !ProcessInfo.processInfo.arguments.contains("-ui-testing"),!brew.matchesAccount(model.routerAccount.credential?.token) {
                await brew.synchronize(accountToken:model.routerAccount.credential?.token)
            }
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds:10_000_000_000) } catch { return }
                if scenePhase == .active { await brew.refresh() }
            }
        }
        .sheet(isPresented:$consent,onDismiss:{
            guard connectAfterConsent else { return }
            connectAfterConsent=false
            connect()
        }) {
            ScrollView {
                VStack(alignment:.leading,spacing:20) {
                    TeaText(model.t("Бесплатный VPN", "Free VPN"),size:22,weight:.semibold)
                    TeaText(model.t("TeaVPN использует случайный идентификатор устройства, баланс времени и счётчики подключения и трафика для предоставления бесплатного VPN через Кыргызстан. Интернет-трафик проходит через сервер TeaVPN. Условия и политика конфиденциальности доступны в информации о бесплатном VPN.", "TeaVPN uses a random device identifier, time balance and connection/traffic counters to provide free VPN through Kyrgyzstan. Your internet traffic passes through a TeaVPN server. See free VPN information for terms and privacy policy."),size:15)
                        .fixedSize(horizontal:false,vertical:true)
                    TeaButton(title:model.t("ПОДКЛЮЧИТЬ VPN", "CONNECT VPN")) {
                        acceptedDisclosure=true
                        connectAfterConsent=true
                        consent=false
                    }.accessibilityIdentifier("brew.consent.continue")
                    TeaButton(title:model.t("ОТМЕНА", "CANCEL"),kind:.secondary) {
                        connectAfterConsent=false
                        consent=false
                    }.accessibilityIdentifier("brew.consent.cancel")
                }.padding(24)
            }.background(c.background)
                .environment(\.tea,TeaPalette.dark).preferredColorScheme(.dark)
                .presentationDetents([.medium,.large]).presentationDragIndicator(.visible)
        }
    }
    private var paid:Bool { account.snapshot?.subscription.status == "active" }
    private func connect() {
        if paid {
            guard let token=model.routerAccount.credential?.token,let country=account.selectedCountry else { model.selectTab(.home);return }
            Task { await vpn.connect(token:token,country:country) }
        } else if let token=brew.token,brew.canConnect {
            Task { await vpn.connectBrew(token:token) }
        }
    }
    private func stopFree() async {
        // The extension owns the scoped VPN token and sends the close request.
        await brew.refresh()
    }
}

private struct BrewCupButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View { configuration.label }
}

private struct BrewStrengthBar: View {
    let value: Double
    private let count=12
    var body: some View {
        let progress=max(0,min(1,value))*Double(count)
        HStack(spacing:4) {
            ForEach(0..<count,id:\.self) { index in
                GeometryReader { geometry in
                    let fraction=max(0,min(1,progress-Double(index)))
                    ZStack(alignment:.leading) {
                        RoundedRectangle(cornerRadius:2).fill(Color(hex:0x26332A))
                        RoundedRectangle(cornerRadius:2).fill(Color(hex:0xADC59F))
                            .frame(width:geometry.size.width*CGFloat(fraction))
                    }.clipped()
                }.frame(height:8)
            }
        }.padding(4).background(Color(hex:0x141E17),in:RoundedRectangle(cornerRadius:5))
            .accessibilityElement(children:.ignore).accessibilityLabel("TEA STRENGTH")
            .accessibilityValue("\(Int(max(0,min(1,value))*100))%")
    }
}
