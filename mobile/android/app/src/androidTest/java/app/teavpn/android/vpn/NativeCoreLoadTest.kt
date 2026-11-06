package app.teavpn.android.vpn

import androidx.test.ext.junit.runners.AndroidJUnit4
import libXray.LibXray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

/** Runs the packaged ABI, not a host stub; intentionally needs no VPN credentials. */
@RunWith(AndroidJUnit4::class)
class NativeCoreLoadTest {
    @Test fun packagedCoreLoadsAndReportsVersionWithoutOpeningATunnel() {
        val version = JSONObject(LibXray.invoke("""{"apiVersion":3,"method":"xrayVersion","payload":{}}"""))
        assertTrue(version.getBoolean("success"))
        assertTrue(version.getJSONObject("data").getString("version").contains("26.10.31"))
        val state = JSONObject(LibXray.invoke("""{"apiVersion":3,"method":"getXrayState","payload":{}}"""))
        assertTrue(state.getBoolean("success"))
        assertFalse(state.getJSONObject("data").getBoolean("running"))
    }
}
