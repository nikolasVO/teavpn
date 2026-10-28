import SwiftUI

struct DemoLabScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    private func scenarioName(_ value: DemoScenario) -> String {
        switch value {
        case .normal: return model.t("Обычное демо", "Normal demo")
        case .connectionError: return model.t("Ошибка подключения", "Connection error")
        case .offline: return model.t("Нет интернета", "No internet")
        }
    }
    private func accessName(_ value: AccessStatus) -> String {
        switch value {
        case .active: return model.t("Активная подписка", "Active access")
        case .expired: return model.t("Подписка истекла", "Expired access")
        case .none: return model.t("Нет подписки", "No subscription")
        }
    }
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Тестовые состояния", "Test scenarios"), subtitle: model.t("Только для проверки интерфейса", "For UI testing only"))
            VStack(alignment: .leading, spacing: 8) {
                TeaText(model.t("ПОДКЛЮЧЕНИЕ", "CONNECTION"), size: 11, weight: .semibold).foregroundStyle(c.muted)
                ForEach(DemoScenario.allCases, id: \.rawValue) { value in
                    SelectionRow(title: scenarioName(value), subtitle: "", selected: model.scenario == value) {
                        model.disconnect(); model.scenario = value
                    }.accessibilityIdentifier("scenario." + value.rawValue)
                }
            }
            VStack(alignment: .leading, spacing: 8) {
                TeaText(model.t("ПОДПИСКА", "ACCESS"), size: 11, weight: .semibold).foregroundStyle(c.muted)
                ForEach(AccessStatus.allCases, id: \.rawValue) { value in
                    SelectionRow(title: accessName(value), subtitle: "", selected: model.access == value) { model.setAccess(value) }
                        .accessibilityIdentifier("scenario.access." + value.rawValue)
                }
            }
            TeaButton(title: model.t("Проверить подключение", "Test connection")) { model.selectTab(.home) }
            TeaButton(title: model.t("Показать пример активации", "Show activation example"), kind: .secondary) {
                model.setAccess(.active); model.navigate(.activated)
            }
            TeaText(model.t("Эти действия не затрагивают реальные аккаунты, оплату и серверы.", "These actions do not affect real accounts, payments or servers."), size: 12).foregroundStyle(c.muted)
        }
    }
}
