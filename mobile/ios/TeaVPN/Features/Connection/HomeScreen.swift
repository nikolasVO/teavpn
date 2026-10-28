import SwiftUI

struct HomeScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    private var status: String {
        switch model.connection.phase {
        case .disconnected: return model.t("Не подключено", "Not connected")
        case .connecting: return model.t("Демо-подключение…", "Demo connecting…")
        case .demoActive: return model.t("Демо включено", "Demo is active")
        case .failed: return model.t("Ошибка подключения", "Connection error")
        case .offline: return model.t("Нет интернета", "No internet")
        }
    }
    var body: some View {
        ScreenBody {
            VStack(alignment: .leading, spacing: 7) {
                TeaText(model.t("Ваше соединение", "Your connection"), size: 14).foregroundStyle(c.muted)
                TeaText(status, size: 29, weight: .bold)
                    .foregroundStyle(model.connection.phase == .demoActive ? c.accentText : c.text)
                    .accessibilityIdentifier("connection.status")
                TeaText(model.t("Деморежим · Трафик не защищён", "Demo mode · Traffic is not protected"), size: 12)
                    .foregroundStyle(c.warning).accessibilityIdentifier("connection.disclaimer")
            }
            VStack(spacing: 18) {
                PowerButton().padding(.top, 24)
                if model.connection.phase == .demoActive {
                    TimelineView(.periodic(from: .now, by: 1)) { context in
                        TeaText(model.t("Демо-сеанс • ", "Demo session • ") + TimeDisplay.session(model.connection.elapsed(at: context.date)), size: 15, weight: .semibold)
                            .foregroundStyle(c.text).monospacedDigit()
                    }
                } else {
                    TeaText(model.t(model.isConnecting ? "Нажмите, чтобы отменить" : "Нажмите, чтобы посмотреть демо", model.isConnecting ? "Tap to cancel" : "Tap to try the demo"), size: 14)
                        .foregroundStyle(c.muted).multilineTextAlignment(.center)
                }
            }.frame(maxWidth: .infinity).padding(.bottom, 8)
            if model.connection.phase == .failed || model.connection.phase == .offline {
                InfoCard(title: model.t("Тестовое состояние", "Simulated state"), message: model.t("Этот сценарий включён в разделе «О приложении → Тестовые состояния». Настоящая сеть не проверялась.", "This scenario is enabled in About → Test scenarios. The real network was not checked."), warning: true)
                TeaButton(title: model.t("Повторить попытку", "Try again")) { model.requestConnection() }
            }
            ServerCard(server: model.selectedServer,
                subtitle: model.selectedServer.city(model.language) + (model.settings.automaticServer ? model.t(" · Автовыбор", " · Automatic") : ""),
                selected: false, showArrow: true) { model.selectTab(.servers) }
            HStack {
                TeaText("↓  —", size: 16, weight: .semibold).frame(maxWidth: .infinity)
                TeaText("↑  —", size: 16, weight: .semibold).frame(maxWidth: .infinity)
            }.foregroundStyle(c.text).padding(24).background(c.surface, in: RoundedRectangle(cornerRadius: 16))
            TeaText(model.t("VPN-туннель не создан. Счётчики появятся после подключения настоящего VPN-движка.", "No VPN tunnel has been created. Traffic counters require a real VPN engine."), size: 12)
                .foregroundStyle(c.muted).multilineTextAlignment(.center).frame(maxWidth: .infinity)
        }
    }
}
struct PowerButton: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    var body: some View {
        Button { model.requestConnection() } label: {
            ZStack {
                Circle().fill(c.surface).frame(width: 249, height: 249)
                Circle().fill(c.elevated).frame(width: 217, height: 217)
                Circle().fill(c.accent).frame(width: 175, height: 175)
                if model.isConnecting {
                    ProgressView().controlSize(.large).tint(c.onAccent).frame(width: 64, height: 64)
                } else { AssetIcon(name: model.connection.phase == .demoActive ? "check" : "power", tint: c.onAccent) }
            }.frame(width: 249, height: 249).contentShape(Circle())
        }.buttonStyle(.plain).accessibilityIdentifier("connection.power")
            .accessibilityLabel(model.t(model.isConnecting ? "Отменить демо-подключение" : "Включить или выключить демо", model.isConnecting ? "Cancel demo connection" : "Toggle demo connection"))
    }
}
struct PermissionScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Пробное подключение", "Try a demo connection"), subtitle: model.t("Это не системный запрос разрешения VPN", "This is not a system VPN permission prompt"))
            InfoCard(title: model.t("Сейчас только демонстрация", "Currently a demo only"), message: model.t("Кнопка покажет анимацию и таймер. Конфигурация VPN не добавляется, IP не меняется, трафик не шифруется этим приложением.", "The button shows an animation and timer. It does not install a VPN configuration, change your IP, or encrypt your traffic."), warning: true)
            InfoCard(title: model.t("В рабочей версии", "In the production version"), message: model.t("После подключения VPN-движка iOS отдельно попросит разрешить добавление VPN-конфигурации.", "After a VPN engine is integrated, iOS will separately ask permission to add a VPN configuration."))
            TeaButton(title: model.t("Запустить демо", "Start the demo")) { model.acceptDemoExplanation() }
                .accessibilityIdentifier("permission.startDemo")
            TeaButton(title: model.t("Назад", "Back"), kind: .secondary) { model.goBack() }
        }
    }
}
