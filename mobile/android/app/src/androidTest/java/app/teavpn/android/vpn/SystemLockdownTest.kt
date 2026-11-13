package app.teavpn.android.vpn

import android.os.Build
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant

/** Opt-in: the isolated emulator's VPN settings must be enabled by its operator. */
@RunWith(AndroidJUnit4::class)
class SystemLockdownTest {
    @Test fun installedPackageActuallyHasAlwaysOnAndLockdownEnabled() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("systemLockdownE2e") == "true")
        assertTrue(Build.VERSION.SDK_INT >= 29)
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        assertNull(PhoneVpnManager.permissionIntent(context))
        // The real declared service must establish a TUN before Android
        // recognizes its owner. The invalid local key then retains its sink.
        val user = JSONObject().put("id", "11111111-1111-4111-8111-111111111111").put("encryption", "none")
        val endpoint = JSONObject().put("address", "192.0.2.1").put("port", 443).put("users", JSONArray().put(user))
        val outbound = JSONObject().put("protocol", "vless").put("settings", JSONObject().put("vnext", JSONArray().put(endpoint)))
            .put("streamSettings", JSONObject().put("network", "tcp").put("security", "reality")
                .put("realitySettings", JSONObject().put("serverName", "example.com").put("publicKey", "invalid-key")))
        val config = JSONObject().put("teavpn", JSONObject().put("kill_switch", true)).put("outbounds", JSONArray().put(outbound))
        try {
            assertNotNull(PhoneVpnManager.start(context, config.toString(), Instant.now().plusSeconds(120).toString()))
            val deadline = System.nanoTime() + 15_000_000_000L
            while (System.nanoTime() < deadline && !TeaVpnService.guardProtected()) Thread.sleep(50)
            assertTrue("The service must retain the established packet sink", TeaVpnService.guardProtected())
            val (alwaysOn, lockdown) = TeaVpnService.systemProtection()
            assertTrue("The system must recognize the established package as always-on VPN", alwaysOn)
            assertTrue("The system must enforce block connections without VPN", lockdown)
            if (InstrumentationRegistry.getArguments().getString("holdForExternalKill") == "true") {
                InstrumentationRegistry.getInstrumentation().sendStatus(0,
                    android.os.Bundle().apply { putString("stream", "\nLOCKDOWN_GUARD_READY_FOR_EXTERNAL_KILL\n") })
                Thread.sleep(30_000)
            }
        } finally {
            PhoneVpnManager.stop(context)
        }
    }
}
