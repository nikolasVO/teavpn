package app.teavpn.android

import androidx.compose.ui.test.*
import app.teavpn.core.AccessStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Exercises the real NavHost and screen actions with isolated, offline storage. */
class NavigationRegressionTest : OfflineComposeTest() {
    @Test fun switchingAuthFormsDoesNotCreateABackStackLoop() {
        compose.onNodeWithText("Продолжить").performScrollTo().performClick()
        compose.onNodeWithText("Уже есть аккаунт? Войти").performScrollTo().performClick()
        compose.onNodeWithText("Нет аккаунта? Зарегистрироваться").performScrollTo().performClick()
        compose.onNodeWithContentDescription("Назад").performClick()
        compose.onNodeWithText("Интернет без границ").assertIsDisplayed()
    }

    @Test fun recoveryBackReturnsToLogin() {
        compose.onNodeWithText("Уже есть аккаунт? Войти").performScrollTo().performClick()
        compose.onNodeWithText("Забыли пароль?").performScrollTo().performClick()
        compose.onNodeWithText("Вернуться ко входу").performScrollTo().performClick()
        compose.onNodeWithText("С возвращением").assertIsDisplayed()
    }

    @Test fun demoLabHomeActionReturnsToRootInsteadOfPushingAnotherHome() {
        enterDemo()
        compose.onNodeWithText("Подписка").performClick()
        compose.onNodeWithText("Тестовые состояния доступа").performScrollTo().performClick()
        compose.onNodeWithText("Подписка").assertIsSelected()
        compose.onNodeWithText("Посмотреть главную").performScrollTo().performClick()
        compose.onNodeWithText("Профиль").performClick()
        compose.onNodeWithText("Настройки").performScrollTo().performClick()
        compose.onNodeWithContentDescription("Назад").performClick()
        compose.onNodeWithText("Демо-аккаунт · без авторизации").assertIsDisplayed()
        compose.runOnIdle {
            assertEquals("profile", nav.currentDestination?.route)
            nav.popBackStack()
            assertEquals("home", nav.currentDestination?.route)
            assertNull("Home is the root, without a retained demo lab", nav.previousBackStackEntry)
        }
    }

    @Test fun activationExampleMakesTheSelectedDemoAccessActive() {
        enterDemo()
        compose.onNodeWithText("Подписка").performClick()
        compose.onNodeWithText("Тестовые состояния доступа").performScrollTo().performClick()
        compose.onNodeWithText("Истекла").performScrollTo().performClick()
        compose.onNodeWithText("Посмотреть активацию").performScrollTo().performClick()
        compose.onNodeWithText("Перейти к подключению").performScrollTo().performClick()
        compose.onNodeWithContentDescription("Запустить демо-подключение").performScrollTo().performClick()
        compose.onNodeWithText("Продолжить в деморежиме").performScrollTo().assertIsDisplayed()
    }

    @Test fun autoStartWithoutAccessOpensSubscriptionAboveHome() {
        compose.runOnIdle {
            model.updateSettings { it.copy(connectOnLaunch = true) }
            model.setAccess(AccessStatus.EXPIRED)
        }
        compose.onNodeWithText("Посмотреть демоверсию").performScrollTo().performClick()
        compose.onNodeWithText("Моя подписка").assertIsDisplayed()
        compose.runOnIdle { assertEquals("home", nav.previousBackStackEntry?.destination?.route) }
    }

    @Test fun autoStartExplanationHasHomeAsItsRoot() {
        compose.runOnIdle { model.updateSettings { it.copy(connectOnLaunch = true) } }
        compose.onNodeWithText("Посмотреть демоверсию").performScrollTo().performClick()
        compose.onNodeWithText("Продолжить в деморежиме").performScrollTo().performClick()
        compose.runOnIdle {
            assertEquals("home", nav.currentDestination?.route)
            assertNull(nav.previousBackStackEntry)
        }
    }

    private fun enterDemo() {
        compose.onNodeWithText("Посмотреть демоверсию").performScrollTo().performClick()
        compose.onNodeWithText("Ваше соединение").assertIsDisplayed()
    }
}
