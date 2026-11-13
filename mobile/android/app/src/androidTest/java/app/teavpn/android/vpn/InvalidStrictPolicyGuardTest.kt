package app.teavpn.android.vpn

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.time.Instant

/** Opt-in, isolated disposable app data only. Never run on an enrolled device. */
@RunWith(AndroidJUnit4::class)
class InvalidStrictPolicyGuardTest {
    @Test fun invalidFirstSignedPolicyAcquiresGuardBeforeVerificationFails() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("invalidStrictPolicyE2e") == "true")
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        assertFalse("Use a disposable unenrolled emulator", PinnedRuStore(context).enrolled())
        assertNull(PhoneVpnManager.permissionIntent(context))
        val outbound = JSONObject().put("protocol", "vless").put("settings", JSONObject().put("vnext", JSONArray()
            .put(JSONObject().put("address", "192.0.2.1").put("port", 443).put("users", JSONArray()
                .put(JSONObject().put("id", "11111111-1111-4111-8111-111111111111").put("encryption", "none"))))))
            .put("streamSettings", JSONObject().put("network", "tcp").put("security", "tls")
                .put("tlsSettings", JSONObject().put("serverName", "example.com")))
        val source = JSONObject().put("outbounds", JSONArray().put(outbound)).put("teavpn", JSONObject()
            .put("pinned_ru", JSONObject()).put("selected_country", "DE").put("routing_scope", "pinned_ru_split"))
        try {
            assertNotNull(PhoneVpnManager.start(context, source.toString(), Instant.now().plusSeconds(120).toString()))
            val deadline = System.nanoTime() + 15_000_000_000L
            while (System.nanoTime() < deadline && !TeaVpnService.guardProtected()) Thread.sleep(50)
            assertTrue("Verification failure must retain the first-start packet sink", TeaVpnService.guardProtected())
            assertEquals("pinned_policy_rejected", PhoneVpnManager.state.value.errorCode)
            assertTrue("Mandatory enrollment must persist after rejection", PinnedRuStore(context).enrolled())
        } finally {
            PhoneVpnManager.stop(context)
            val deadline = System.nanoTime() + 8_000_000_000L
            while (System.nanoTime() < deadline && TeaVpnService.guardProtected()) Thread.sleep(50)
            // These files did not exist before this disposable opt-in test.
            for (suffix in listOf("", ".bak", ".new")) File(context.noBackupFilesDir, "pinned-ru-policy.json$suffix").delete()
        }
    }
}
