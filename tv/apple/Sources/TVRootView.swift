import SwiftUI

struct TVRootView: View {
    @ObservedObject var model: TVModel
    @Environment(\.colorScheme) private var scheme
    @Namespace private var focusScope
    @State private var resetConfirmation = false

    var body: some View {
        ZStack {
            TeaTV.background(scheme).ignoresSafeArea()
            Group {
                if !model.entered { welcome }
                else if model.consentPresented { consent.onExitCommand { model.cancelConsent() } }
                else if model.route == .home { shell }
                else { shell.onExitCommand { model.back() } }
            }
            .padding(.horizontal, 60).padding(.vertical, 32)
        }
        .font(.system(size: 25, weight: .medium, design: .monospaced))
        .foregroundStyle(TeaTV.text(scheme))
        .focusScope(focusScope)
        .alert("Сбросить локальные данные?", isPresented: $resetConfirmation) {
            Button("Отмена", role: .cancel) {}
            Button("Сбросить", role: .destructive) { model.reset() }
        } message: { Text("Будут удалены тема, выбранная локация и согласие на демо. Настройки сети Apple TV не изменятся.") }
    }

    private var primaryRoute: TVRoute {
        switch model.route { case .servers: return .home; case .demo: return .settings; default: return model.route }
    }
    private var brand: some View {
        HStack(spacing: 15) {
            TVTeaMark()
            Text("TeaVPN").font(.system(size: 35, weight: .medium, design: .monospaced))
            Text("// TV").font(.system(size: 19, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
        }
        .accessibilityElement(children: .combine)
    }

    private var welcome: some View {
        HStack(spacing: 100) {
            VStack(alignment: .leading, spacing: 30) {
                brand
                Text("Ваш большой экран.\nВаш TEA VPN.")
                    .font(.system(size: 64, weight: .bold, design: .monospaced)).lineSpacing(5)
                Text("Приложение для Apple TV — в знакомой стилистике, с управлением пультом.")
                    .foregroundStyle(TeaTV.secondary(scheme)).font(.system(size: 28, design: .monospaced)).frame(maxWidth: 700, alignment: .leading)
                Text("Сейчас доступна локальная демонстрация. Сервер не подключён, интернет-трафик не защищается.")
                    .font(.system(size: 23, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme)).frame(maxWidth: 720, alignment: .leading)
                Button { model.enter() } label: { Text("[ ОТКРЫТЬ ДЕМО ]") }
                    .buttonStyle(TVActionStyle(accent: true)).prefersDefaultFocus(in: focusScope)
                Text("Никаких аккаунтов и паролей для демо").font(.system(size: 20, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
            }
            Spacer(minLength: 0)
            TVAsciiGlobe().frame(width: 440, height: 440)
        }
    }

    private var shell: some View {
        VStack(alignment: .leading, spacing: 30) {
            HStack { brand; Spacer(); demoBadge }
            HStack(spacing: 16) {
                ForEach([TVRoute.home, .help, .settings]) { route in
                    Button { model.navigate(route) } label: {
                        Label(route.title, systemImage: route.symbol).font(.system(size: 22, weight: primaryRoute == route ? .semibold : .regular, design: .monospaced))
                    }.buttonStyle(TVActionStyle(accent: primaryRoute == route))
                    .accessibilityAddTraits(primaryRoute == route ? [.isSelected] : [])
                }
                Spacer(minLength: 0)
            }.focusSection()
            Group {
                switch model.route {
                case .home: home
                case .servers: servers
                case .settings: settings
                case .demo: scenarios
                case .help: help
                }
            }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            HStack {
                Image(systemName: "info.circle")
                Text("Локальный демо-режим • VPN не подключён • Трафик не защищён приложением")
                Spacer()
                if model.route != .home { Text("‹  Назад — главная") }
            }.font(.system(size: 18, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
        }
    }
    private var demoBadge: some View {
        HStack(spacing: 8) {
            Text("[ ДЕМО · БЕЗ СЕРВЕРА ]").font(.system(size: 17, weight: .semibold, design: .monospaced)).tracking(1)
        }.padding(.horizontal, 18).padding(.vertical, 12).foregroundStyle(TeaTV.accent(scheme))
    }
    private var home: some View {
        HStack(alignment: .top, spacing: 32) {
            VStack(spacing: 22) {
                TVAsciiGlobe().frame(width: 300, height: 270)
                Text((model.sessionRunning ? "■ " : "□ ") + model.phaseTitle).font(.system(size: 30, weight: .medium, design: .monospaced)).foregroundStyle(TeaTV.accent(scheme))
                Text(model.phaseDescription).font(.system(size: 23, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme)).multilineTextAlignment(.center)
                Button { model.requestConnection() } label: {
                    Text("[ " + model.powerTitle.uppercased() + " ]").font(.system(size: 23, weight: .medium, design: .monospaced)).frame(maxWidth: .infinity)
                }.buttonStyle(TVActionStyle(accent: true)).prefersDefaultFocus(in: focusScope)
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    Text(TimeDisplay.session(model.connection.elapsed(at: context.date)))
                        .font(.system(size: 25, weight: .medium, design: .monospaced))
                }.accessibilityLabel("Длительность демонстрации")
                Text("Без реального VPN-туннеля").font(.system(size: 19, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
            }.frame(maxWidth: .infinity).padding(24).background(TeaTV.surface(scheme), in: RoundedRectangle(cornerRadius: 8)).overlay(RoundedRectangle(cornerRadius: 8).stroke(TeaTV.border(scheme), style: StrokeStyle(lineWidth: 1, dash: [3, 5])))
            VStack(alignment: .leading, spacing: 24) {
                Text("Локация").font(.system(size: 20, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
                HStack(spacing: 20) {
                    flag(model.selectedServer.id)
                    VStack(alignment: .leading, spacing: 6) {
                        Text(model.selectedServer.countryRU).font(.system(size: 34, weight: .bold, design: .monospaced))
                        Text(model.selectedServer.cityRU).foregroundStyle(TeaTV.secondary(scheme))
                    }
                }
                Text(model.settings.automaticServer ? "Автовыбор • пример Нидерландов" : "Выбрана вручную • демонстрационная локация")
                    .font(.system(size: 21, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
                Button { model.navigate(.servers) } label: { Label("Изменить локацию", systemImage: "globe").frame(maxWidth: .infinity, alignment: .leading) }
                    .buttonStyle(TVActionStyle())
                Divider().padding(.vertical, 6)
                Label("Доступ в демонстрации", systemImage: "person.crop.circle").font(.system(size: 24, weight: .bold, design: .monospaced))
                Text(accessTitle(model.access)).foregroundStyle(TeaTV.secondary(scheme))
                Button { model.navigate(.demo) } label: { Label("Проверить сценарии", systemImage: "play.rectangle").frame(maxWidth: .infinity, alignment: .leading) }
                    .buttonStyle(TVActionStyle())
            }.frame(maxWidth: .infinity, alignment: .leading).padding(36)
        }
    }
    private var servers: some View {
        VStack(alignment: .leading, spacing: 20) {
            title("Регион", detail: "Пять примеров серверов. Пинг и скорость не измеряются.")
            Button { model.chooseServer(nil) } label: {
                HStack { Label("Автоматически", systemImage: "sparkles"); Spacer(); Text("Нидерланды · пример").foregroundStyle(TeaTV.secondary(scheme)); selectedMark(model.settings.automaticServer) }
            }.buttonStyle(TVActionStyle()).prefersDefaultFocus(in: focusScope)
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 20) {
                ForEach(DemoData.servers) { server in
                    Button { model.chooseServer(server.id) } label: {
                        HStack(spacing: 20) {
                            flag(server.id)
                            VStack(alignment: .leading, spacing: 5) { Text(server.countryRU).font(.system(size: 27, weight: .bold, design: .monospaced)); Text(server.cityRU).font(.system(size: 20, design: .monospaced)) }
                            Spacer(); selectedMark(!model.settings.automaticServer && model.settings.selectedServerID == server.id)
                        }.frame(maxWidth: .infinity, minHeight: 68)
                    }.buttonStyle(TVActionStyle())
                }
            }.focusSection()
        }
    }
    private var settings: some View {
        VStack(alignment: .leading, spacing: 28) {
            title("Настройки", detail: "Параметры сохраняются только на этом Apple TV.")
            Text("Внешний вид").font(.system(size: 26, weight: .bold, design: .monospaced))
            HStack(spacing: 20) {
                themeButton(.dark, "Тёмная", "moon")
                themeButton(.light, "Светлая", "sun.max")
                themeButton(.system, "Как в системе", "tv")
            }.focusSection()
            VStack(alignment: .leading, spacing: 15) {
                Label("Управление пультом", systemImage: "appletvremote.gen4").font(.system(size: 27, weight: .bold, design: .monospaced))
                Text("Стрелки или свайп — перемещение. Нажатие — выбор. Кнопка «Назад» возвращает на главную; на главной работает системный выход.")
                    .font(.system(size: 24, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
            }.padding(30).frame(maxWidth: .infinity, alignment: .leading).background(TeaTV.surface(scheme), in: RoundedRectangle(cornerRadius: 8))
            HStack(spacing: 20) {
                Button { model.navigate(.demo) } label: { Label("Тестовые состояния", systemImage: "play.rectangle") }.buttonStyle(TVActionStyle())
                Button { resetConfirmation = true } label: { Label("Сбросить локальные данные", systemImage: "trash") }.buttonStyle(TVActionStyle())
            }.focusSection()
            Text("Сессия демо не восстанавливается после перезапуска и останавливается при переходе приложения в фон.")
                .font(.system(size: 21, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
        }
    }
    private var scenarios: some View {
        VStack(alignment: .leading, spacing: 26) {
            title("Проверка сценариев", detail: "Только состояние интерфейса. Подписка не проверяется и не оформляется.")
            if let notice = model.notice { Text(notice).font(.system(size: 21, design: .monospaced)).padding(20).background(TeaTV.lime.opacity(0.12), in: RoundedRectangle(cornerRadius: 8)) }
            Text("Подключение").font(.system(size: 26, weight: .bold, design: .monospaced))
            HStack(spacing: 20) {
                scenarioButton(.normal, "Успешное демо", "play.circle")
                scenarioButton(.connectionError, "Ошибка", "exclamationmark.triangle")
                scenarioButton(.offline, "Нет сети", "wifi.slash")
            }.focusSection()
            Text("Доступ").font(.system(size: 26, weight: .bold, design: .monospaced))
            HStack(spacing: 20) {
                accessButton(.active); accessButton(.expired); accessButton(.none)
            }.focusSection()
            Button { model.navigate(.home) } label: { Label("Перейти к демонстрации", systemImage: "arrow.right") }.buttonStyle(TVActionStyle(accent: true))
        }
    }
    private var help: some View {
        HStack(alignment: .top, spacing: 35) {
            VStack(alignment: .leading, spacing: 22) {
                title("Роутер", detail: "Что уже работает и что понадобится для подключения.")
                info("Сейчас", "Навигация пультом, выбор локации, настройки и состояния подключения работают локально.", "checkmark.circle")
                info("Следующий этап", "Потребуются сервер, VPN-движок, системное разрешение Apple TV и проверка реального туннеля. Пока ни один из этих шагов не выполняется.", "network")
                Button { model.navigate(.home) } label: { Label("На главную", systemImage: "house") }.buttonStyle(TVActionStyle())
            }.frame(maxWidth: .infinity, alignment: .leading)
            VStack(alignment: .leading, spacing: 23) {
                TVAsciiRouter().frame(width: 300, height: 190)
                Label("Через роутер", systemImage: "wifi.router").font(.system(size: 32, weight: .bold, design: .monospaced))
                Text("Для телевизоров и проекторов без подходящего VPN-клиента можно использовать VPN на совместимом роутере.")
                    .font(.system(size: 25, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
                Text("1. Уточните модель и прошивку роутера.\n\n2. На компьютере откройте локальную панель TEA VPN для роутеров и подготовьте план.\n\n3. После получения данных сервера потребуется настройка и проверка DNS/маршрутизации на устройстве.")
                    .font(.system(size: 23, design: .monospaced)).lineSpacing(3)
                Text("Настройки сети Apple TV этим экраном не меняются. Проверяйте статус VPN в приложении управления роутером.")
                    .font(.system(size: 20, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
            }.padding(32).frame(maxWidth: .infinity, alignment: .leading).background(TeaTV.surface(scheme), in: RoundedRectangle(cornerRadius: 8))
        }
    }
    private var consent: some View {
        VStack(alignment: .leading, spacing: 28) {
            brand
            Label("Перед первым запуском", systemImage: "info.circle").font(.system(size: 46, weight: .bold, design: .monospaced))
            Text("Вы запускаете демонстрацию интерфейса.").font(.system(size: 32, weight: .bold, design: .monospaced))
            Text("Приложение не подключается к VPN-серверу, не устанавливает системный VPN-профиль и не защищает трафик. Состояние «Демо активно» показывает только результат локального сценария.")
                .font(.system(size: 29, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme)).lineSpacing(8)
            Text("Данные аккаунта, пароль и оплата не требуются.").font(.system(size: 24, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme))
            HStack(spacing: 24) {
                Button("Понятно, запустить демо") { model.acceptConsent() }.buttonStyle(TVActionStyle(accent: true)).prefersDefaultFocus(in: focusScope)
                Button("Назад") { model.cancelConsent() }.buttonStyle(TVActionStyle())
            }.padding(.top, 15)
        }.frame(maxWidth: 1200, alignment: .leading)
    }
    private func title(_ text: String, detail: String) -> some View {
        VStack(alignment: .leading, spacing: 10) { Text(text).font(.system(size: 38, weight: .bold, design: .monospaced)); Text("// " + detail).font(.system(size: 22, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme)) }
    }
    private func selectedMark(_ selected: Bool) -> some View {
        Image(systemName: selected ? "checkmark.circle.fill" : "circle").font(.system(size: 25, design: .monospaced)).opacity(selected ? 1 : 0.25)
    }
    private func flag(_ id: String) -> some View {
        Text("[ " + id.uppercased() + " ]").font(.system(size: 24, design: .monospaced)).foregroundStyle(TeaTV.accent(scheme)).accessibilityHidden(true)
    }
    private func themeButton(_ value: ThemeMode, _ text: String, _ symbol: String) -> some View {
        Button { model.setTheme(value) } label: { HStack { Label(text, systemImage: symbol); Spacer(); selectedMark(model.settings.theme == value) }.frame(maxWidth: .infinity) }.buttonStyle(TVActionStyle())
    }
    private func scenarioButton(_ value: DemoScenario, _ text: String, _ symbol: String) -> some View {
        Button { model.setScenario(value) } label: { HStack { Label(text, systemImage: symbol); Spacer(); selectedMark(model.scenario == value) }.frame(maxWidth: .infinity) }.buttonStyle(TVActionStyle())
    }
    private func accessTitle(_ value: AccessStatus) -> String {
        switch value { case .active: return "Доступ активен"; case .expired: return "Доступ истёк"; case .none: return "Нет подписки" }
    }
    private func accessButton(_ value: AccessStatus) -> some View {
        Button { model.setAccess(value) } label: { HStack { Text(accessTitle(value)); Spacer(); selectedMark(model.access == value) }.frame(maxWidth: .infinity) }.buttonStyle(TVActionStyle())
    }
    private func info(_ title: String, _ text: String, _ symbol: String) -> some View {
        VStack(alignment: .leading, spacing: 12) { Label(title, systemImage: symbol).font(.system(size: 28, weight: .bold, design: .monospaced)); Text(text).font(.system(size: 24, design: .monospaced)).foregroundStyle(TeaTV.secondary(scheme)) }
    }
}
