package app.teavpn.android

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import app.teavpn.android.data.*

class RouterViewModel(application: Application) : AndroidViewModel(application) {
    private val controller = RouterController(RouterApi(), RouterSessionStore(application), viewModelScope)
    val state = controller.state
    fun login(email: String, password: String) = controller.login(email, password)
    fun logout() = controller.logout()
    fun select(id: String) = controller.select(id)
    fun refresh() = controller.refresh()
    fun change(action: String, domain: String? = null) = controller.change(action, domain)
    fun acknowledgeUnknown() = controller.acknowledgeUnknown()
}
