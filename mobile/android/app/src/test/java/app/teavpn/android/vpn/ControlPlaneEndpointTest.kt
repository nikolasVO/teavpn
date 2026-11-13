package app.teavpn.android.vpn

import java.net.URL
import org.junit.Assert.*
import org.junit.Test

class ControlPlaneEndpointTest {
    @Test fun onlyFixedHttpsConfigurationEndpointCanBypassManagedTun() {
        assertTrue(ControlPlaneEndpoint.allowed(URL("https://teavpn.cc/api/mobile/v1/vpn/config")))
        for (value in listOf("https://vpntea.store/api/mobile/v1/vpn/config",
            "http://teavpn.cc/api/mobile/v1/vpn/config",
            "https://teavpn.cc:8443/api/mobile/v1/vpn/config", "https://example.com/api/mobile/v1/vpn/config",
            "https://teavpn.cc.attacker.example/api/mobile/v1/vpn/config", "https://teavpn.cc/api/health",
            "https://user@teavpn.cc/api/mobile/v1/vpn/config", "https://teavpn.cc/api/mobile/v1/vpn/config?server=ru1",
            "https://teavpn.cc/api/mobile/v1/vpn/config#fragment")) {
            assertFalse(value, ControlPlaneEndpoint.allowed(URL(value)))
        }
    }
}
