package app.teavpn.android.vpn

import java.net.URL

/** Only configuration renewal may reach the fixed control API outside a broken TUN. */
internal object ControlPlaneEndpoint {
    fun allowed(url: URL): Boolean = url.protocol == "https" && url.host == "teavpn.cc" &&
        url.port in setOf(-1, 443) && url.userInfo == null && url.ref == null && url.query == null &&
        url.path == "/api/mobile/v1/vpn/config"
}
