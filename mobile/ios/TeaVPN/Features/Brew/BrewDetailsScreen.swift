import SwiftUI

struct BrewDetailsScreen: View {
    let panel:BrewScreen.BrewPanel
    @EnvironmentObject private var model:AppModel
    @EnvironmentObject private var brew:BrewModel
    @Environment(\.tea) private var c
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var calendar:BrewCalendar?
    @State private var league:BrewLeague?
    @State private var notifications:[BrewNotification]=[]
    @State private var prizes:[BrewPrizeClaim]=[]
    @State private var month=Date()
    @State private var selectedDay:BrewDay?
    @State private var issue:String?
    @State private var contact=""
    @State private var prizeConsent=false
    @State private var claiming=false
    @State private var loading=false
    @State private var nickname=""
    @State private var invitationURL:URL?
    private let api=BrewHTTPClient.shared
    private var moscow:Calendar {
        var cal=Calendar(identifier:.gregorian); cal.timeZone=TimeZone(identifier:"Europe/Moscow")!; cal.firstWeekday=2
        return cal
    }
    private var monthID:String {
        let formatter=DateFormatter(); formatter.timeZone=moscow.timeZone; formatter.dateFormat="yyyy-MM"
        return formatter.string(from:month)
    }
    var body:some View {
        VStack(spacing:0) {
            HStack { TeaText(title,size:20,weight:.semibold); Spacer(); Button(model.t("Готово", "Done")) { dismiss() }.frame(minHeight:44) }
                .foregroundStyle(c.accentText).padding(20)
            ScreenBody {
                if loading { ProgressView().frame(maxWidth:.infinity) }
                if let issue { InfoCard(title:model.t("Не удалось загрузить", "Could not load"),message:issue,warning:true) }
                switch panel {
                case .calendar: calendarView
                case .league: leagueView
                case .collection: collectionView
                case .information: informationView
                case .notifications: notificationsView
                }
            }.refreshable { await load() }
        }.buttonStyle(.plain).background(c.background.ignoresSafeArea()).preferredColorScheme(.dark)
            .environment(\.tea,TeaPalette.dark)
            .task(id:monthID) { await load() }
    }
    private var title:String {
        switch panel { case .calendar:return "DAILY BREW_"; case .league:return "TEA LEAGUE_"; case .collection:return "TEA COLLECTION_"; case .information:return "FREE VPN_"; case .notifications:return "TEA REWARDS_" }
    }
    @ViewBuilder private var calendarView:some View {
        HStack {
            Button { month=moscow.date(byAdding:.month,value:-1,to:month)! } label: { TeaText("←",size:24).frame(width:44,height:44) }
            Spacer(); TeaText(monthID,size:18); Spacer()
            Button { month=moscow.date(byAdding:.month,value:1,to:month)! } label: { TeaText("→",size:24).frame(width:44,height:44) }
                .disabled(monthID>=currentMonth)
        }.foregroundStyle(c.accentText)
        HStack { TeaText(model.t("Серия", "Streak")+" / \(brew.state?.streak ?? 0)",size:13); Spacer(); TeaText("BEST / \(brew.state?.bestStreak ?? 0)",size:13) }.foregroundStyle(c.muted)
        ForEach(brew.state?.badges ?? [],id:\.self) { badge in TeaText("[ STATUS / "+badge+" ]",size:12).foregroundStyle(c.accentText) }
        LazyVGrid(columns:Array(repeating:GridItem(.flexible(),spacing:5),count:7),spacing:8) {
            ForEach(["ПН","ВТ","СР","ЧТ","ПТ","СБ","ВС"],id:\.self) { TeaText($0,size:10).foregroundStyle(c.muted) }
            ForEach(0..<leadingDays,id:\.self) { _ in Color.clear.frame(height:50) }
            ForEach(1...daysInMonth,id:\.self) { number in
                let id=monthID+String(format:"-%02d",number)
                let day=calendar?.days.first { $0.day==id }
                Button { selectedDay=day } label: {
                    VStack(spacing:4) {
                        TeaText("\(number)",size:12)
                        TeaText(day?.rewarded == true ? "[*]" : day?.complete == true ? "[_]" : day?.active == true ? "+" : (day?.taps ?? 0)>0 ? "·" : "—",size:11)
                    }.foregroundStyle(day?.active == true ? c.accentText : c.muted)
                        .frame(maxWidth:.infinity,minHeight:50)
                        .overlay(RoundedRectangle(cornerRadius:5).stroke(id==brew.state?.day ? c.accentText : c.border,lineWidth:1))
                        .opacity(id>(brew.state?.day ?? "") ? 0.3 : 1)
                }.buttonStyle(.plain).disabled(day == nil).accessibilityLabel("\(id), \(day?.taps ?? 0) тапов")
            }
        }
        if let day=selectedDay {
            InfoCard(title:day.day,message:"\(day.taps) тапов · "+String(format:"%.0f%%",day.teaStrength ?? 0)+" · \(day.points ?? 0) очков\n+\(day.earnedSeconds) сек · VPN \(day.vpnSeconds) сек\n"+model.t("Задания: ", "Tasks: ")+day.tasks.joined(separator:", "))
        }
        TeaText(model.t("Полностью заварено кружек: ", "Completed cups: ")+"\(calendar?.completedCups ?? 0)",size:13).foregroundStyle(c.text)
        if let reward=brew.state?.nextReward {
            InfoCard(title:model.t("Следующая награда", "Next reward"),message:"\(reward.days) "+model.t("дней подряд", "days in a row")+" · +"+BrewState.duration(reward.seconds))
            ProgressView(value:Double(brew.state?.streak ?? 0),total:Double(reward.days)).tint(c.accent)
        }
        TeaText(model.t("История наград", "Reward history"),size:16).foregroundStyle(c.accentText)
        ForEach(calendar?.rewards ?? []) { reward in
            HStack { TeaText(reward.day ?? String(reward.createdAt.prefix(10)),size:11); Spacer(); TeaText("+"+BrewState.duration(reward.seconds),size:12) }.foregroundStyle(c.muted)
        }
        TeaText(model.t("Активный день — от 270 подтверждённых тапов при базовых настройках. Серия сохраняется между месяцами.", "An active day requires 270 confirmed taps with default settings. Streaks continue across months."),size:12).foregroundStyle(c.muted)
    }
    private var currentMonth:String {
        let format=DateFormatter(); format.timeZone=moscow.timeZone; format.dateFormat="yyyy-MM"; return format.string(from:Date())
    }
    private var daysInMonth:Int { moscow.range(of:.day,in:.month,for:month)?.count ?? 30 }
    private var leadingDays:Int {
        let first=moscow.date(from:moscow.dateComponents([.year,.month],from:month))!
        return (moscow.component(.weekday,from:first)+5)%7
    }
    @ViewBuilder private var leagueView:some View {
        if let league,league.enabled {
            TeaText(league.season ?? "",size:20).foregroundStyle(c.accentText)
            if let end=league.endsAt.flatMap(NativeAccountHTTPClient.date) { Text(end,style:.timer).font(.system(.body,design:.monospaced)).foregroundStyle(c.muted) }
            InfoCard(title:model.t("Ваша позиция", "Your position"),message:"\(league.position.map(String.init) ?? "—") / \(league.points ?? 0) "+model.t("очков", "points"))
            if let remaining=league.pointsToPrize { TeaText(model.t("До призового места: ", "To a prize place: ")+"\(remaining)",size:12).foregroundStyle(c.muted) }
            ForEach(league.leaderboard) { row in
                HStack { TeaText(String(format:"%02d",row.place),size:14).frame(width:35); TeaText(row.nickname,size:13); Spacer(); TeaText("\(row.points)",size:14) }.foregroundStyle(c.text).padding(.vertical,7)
            }
            TeaText(model.t("Призовой фонд", "Prizes"),size:17).foregroundStyle(c.accentText)
            ForEach(league.prizes ?? [],id:\.place) { prize in
                if prize.product != "SUBSCRIPTION" {
                    AsciiRouter(variant:prize.product).frame(height:130).frame(maxWidth:.infinity)
                }
                InfoCard(title:"\(prize.place) / "+prize.title,message:"\(prize.months) "+model.t("мес. · получение по официальным правилам", "months · subject to official rules"))
            }
            ForEach(league.history ?? []) { season in
                TeaText(season.season+" / "+model.t("Результаты утверждены", "Results approved"),size:14).foregroundStyle(c.accentText)
                ForEach(season.winners) { winner in TeaText("\(winner.place). \(winner.nickname) · \(winner.points)",size:12).foregroundStyle(c.muted) }
            }
            TeaText(model.t("Официальные правила", "Official rules"),size:17).foregroundStyle(c.accentText)
            TeaText(league.officialRules ?? "",size:12).foregroundStyle(c.text)
            TeaText(league.appleDisclaimer ?? "",size:11).foregroundStyle(c.muted)
        } else if let league {
            InfoCard(title:"TEA LEAGUE_",message:league.message ?? model.t("Сезон готовится", "The season is being prepared"))
        }
    }
    @ViewBuilder private var collectionView:some View {
        ForEach(brew.state?.badges ?? [],id:\.self) { badge in
            InfoCard(title:"[ ★ ] "+badge,message:model.t("Значок за 90 активных дней подряд", "Badge for 90 consecutive active days"))
        }
        ForEach(["TEA BASIC","MATCHA","SENCHA","DARK TEA","TEA ULTRA","TEA LEGEND"],id:\.self) { cup in
            let unlocked=brew.state?.cups.contains(cup) == true
            HStack(spacing:16) {
                if unlocked {
                    AsciiBrewCup(strength:67,taps:1800,cup:cup,drops:[],preview:true).frame(width:90,height:110).accessibilityHidden(true)
                } else { TeaText("[ ? ]",size:14).foregroundStyle(c.accentText).frame(width:90) }
                VStack(alignment:.leading,spacing:6) {
                    TeaText(cup,size:15).foregroundStyle(c.text)
                    TeaText(cupCondition(cup),size:11).foregroundStyle(c.muted)
                    if unlocked {
                        Button(brew.state?.selectedCup==cup ? model.t("Выбрана", "Selected") : model.t("Выбрать", "Select")) { Task { await brew.saveCup(cup) } }
                            .disabled(brew.state?.selectedCup==cup)
                    }
                }; Spacer()
            }.padding(16).terminalBorder(dashed:false).opacity(unlocked ? 1 : 0.5)
        }
        TeaText(model.t("Кружки меняют оформление и не дают игровых преимуществ.", "Cups are cosmetic and offer no gameplay advantage."),size:12).foregroundStyle(c.muted)
    }
    private func cupCondition(_ value:String)->String {
        switch value {
        case "TEA BASIC":return model.t("Доступна сразу", "Available immediately")
        case "MATCHA":return model.t("7 дней подряд", "7-day streak")
        case "SENCHA":return model.t("14 дней подряд", "14-day streak")
        case "DARK TEA":return model.t("30 дней подряд", "30-day streak")
        case "TEA ULTRA":return model.t("Топ-100 завершённого сезона", "Top 100 in a completed season")
        default:return model.t("Призовое место в завершённом сезоне", "Prize place in a completed season")
        }
    }
    @ViewBuilder private var informationView:some View {
        InfoCard(title:model.t("Заваривай чай. Получай интернет.", "Brew tea. Get connected."),message:model.t("Тапы подтверждает сервер. По базовым правилам: +1 секунда за тап, до 2 700 тапов и 45 минут в день. Сброс — в 00:00 МСК. Каждый бонус действует 30 дней; общий баланс — до 24 часов.", "The server confirms your taps. Default rules: +1 second per tap, up to 2,700 taps and 45 minutes a day. Reset at 00:00 Moscow. Each credit lasts 30 days; the wallet holds up to 24 hours."))
        InfoCard(title:"[ AUTO / KG ]",message:model.t("Бесплатный доступ — только через Кыргызстан: до 20 Мбит/с, до 5 ГБ в сутки, один сеанс одновременно. При недоступности этого пула подключение в другую страну автоматически не выполняется.", "Free access is through Kyrgyzstan only: up to 20 Mbps, 5 GB a day, one session at a time. If this pool is unavailable, the app does not switch to another country."))
        InfoCard(title:model.t("Расход времени", "Time usage"),message:model.t("Время учитывается сервером при активном бесплатном подключении. Неуспешная попытка не расходует баланс. При действующей платной подписке бесплатное время сохраняется.", "The server meters time during active free connections. Failed connection attempts do not spend your balance. Active paid subscriptions preserve your free time."))
        Button(model.t("Политика конфиденциальности", "Privacy policy")) { model.open(Validation.httpsURL(model.configuration.privacyURL),using:openURL,feature:"Privacy") }
        Button(model.t("Условия использования", "Terms of use")) { model.open(Validation.httpsURL(model.configuration.termsURL),using:openURL,feature:"Terms") }
        if let state=brew.state {
            AuthField(title:model.t("Никнейм в TEA LEAGUE", "TEA LEAGUE nickname"),placeholder:state.nickname,value:$nickname)
            TeaButton(title:model.t("СОХРАНИТЬ НИКНЕЙМ", "SAVE NICKNAME"),kind:.secondary) { Task { await preferences(haptics:state.haptics,marketing:state.marketingNotifications) } }
                .disabled(nickname.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
            Toggle(model.t("Тактильный отклик", "Haptic feedback"),isOn:Binding(get:{brew.state?.haptics ?? true},set:{ value in Task { await preferences(haptics:value,marketing:state.marketingNotifications) } }))
            Toggle(model.t("Игровые напоминания", "Game reminders"),isOn:Binding(get:{brew.state?.marketingNotifications ?? false},set:{ value in Task { await preferences(haptics:state.haptics,marketing:value) } }))
            TeaText(model.t("Награды и важные сообщения доступны в разделе уведомлений. Push-уведомления пока не подключены.", "Rewards and important messages appear in Notifications. Push notifications are not connected yet."),size:11).foregroundStyle(c.muted)
        }
        if brew.guest {
            TeaButton(title:model.t("ВОЙТИ ДЛЯ ПРИГЛАШЕНИЙ", "SIGN IN TO INVITE"),kind:.secondary) { dismiss(); model.navigate(.authentication) }
        } else {
            TeaButton(title:model.t("СОЗДАТЬ ПРИГЛАШЕНИЕ", "CREATE INVITATION"),kind:.secondary) { Task { await invite() } }
            if let invitationURL { ShareLink(item:invitationURL) { TeaText(model.t("Поделиться приглашением", "Share invitation"),size:14) } }
            TeaText(model.t("Действуют существующие условия приглашений TeaVPN и ограничения уровня доверия.", "Existing TeaVPN invitation terms and trust-level limits apply."),size:11).foregroundStyle(c.muted)
        }
    }
    @ViewBuilder private var notificationsView:some View {
        if notifications.isEmpty && !loading { TeaText(model.t("Здесь появятся подтверждённые награды", "Confirmed rewards will appear here"),size:13).foregroundStyle(c.muted) }
        ForEach(notifications) { item in InfoCard(title:item.title,message:String(item.createdAt.prefix(16)).replacingOccurrences(of:"T",with:" ")) }
        ForEach(prizes) { prize in
            InfoCard(title:"\(prize.season) / \(prize.place)",message:prize.prize.title+" · "+prize.status)
            if prize.status == "awaiting_claim" && brew.state?.leagueEnabled == true {
                if brew.guest {
                    TeaButton(title:model.t("ВОЙТИ ДЛЯ ПОЛУЧЕНИЯ", "SIGN IN TO CLAIM")) { dismiss(); model.navigate(.authentication) }
                } else {
                    AuthField(title:model.t("Контакт для связи по призу", "Prize contact"),placeholder:model.t("Email или имя пользователя Telegram", "Email or Telegram username"),value:$contact)
                    Toggle(model.t("Принимаю официальные правила получения приза", "I accept the official prize rules"),isOn:$prizeConsent)
                    TeaButton(title:model.t("ПОЛУЧИТЬ ПРИЗ", "CLAIM PRIZE"),busy:claiming) { Task { await claim(prize.id) } }
                        .disabled(!prizeConsent || contact.count<3)
                }
            }
        }
    }
    private func load() async {
        guard let token=brew.token else { return }
        loading=true; defer { loading=false }
        do {
            switch panel {
            case .calendar:calendar=try await api.request("/calendar?month="+monthID,token:token)
            case .league:league=try await api.request("/league",token:token)
            case .notifications:
                let notes:BrewItems<BrewNotification>=try await api.request("/notifications",token:token)
                notifications=notes.items
                let claims:BrewItems<BrewPrizeClaim>=try await api.request("/prizes",token:token); prizes=claims.items
            default:if nickname.isEmpty { nickname=brew.state?.nickname ?? "" }
            }
            issue=nil
        } catch { issue=error.localizedDescription }
    }
    private func preferences(haptics:Bool,marketing:Bool) async {
        guard let token=brew.token,let state=brew.state else { return }
        do {
            struct Reply:Decodable { let saved:Bool }
            let _:Reply=try await api.request("/profile",token:token,method:"PUT",body:["nickname":nickname.isEmpty ? state.nickname : nickname,"haptics":haptics,"marketing_notifications":marketing])
            await brew.refresh()
        } catch { issue=error.localizedDescription }
    }
    private func claim(_ id:String) async {
        guard let token=brew.token else { return }
        claiming=true; defer { claiming=false }
        do {
            struct Reply:Decodable { let status:String }
            let _:Reply=try await api.request("/prizes/"+id+"/claim",token:token,method:"POST",body:["consent":true,"contact":contact])
            contact=""; prizeConsent=false; await load()
        } catch { issue=error.localizedDescription }
    }
    private func invite() async {
        guard let token=brew.token else { return }
        do {
            struct Reply:Decodable { let link:String }
            let result:Reply=try await api.request("/referral",token:token,method:"POST",body:[:])
            guard result.link.hasPrefix("/join/"),let url=URL(string:"https://teavpn.cc"+result.link),url.host=="teavpn.cc" else { throw BrewIssue.invalidResponse }
            invitationURL=url; issue=nil
        } catch { issue=error.localizedDescription }
    }
}
