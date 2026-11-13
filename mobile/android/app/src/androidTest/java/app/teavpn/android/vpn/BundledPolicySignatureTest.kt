package app.teavpn.android.vpn

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.teavpn.android.BuildConfig
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

/** Signed dummy endpoint/UUID; proves the bundled public anchor on the actual device. */
@RunWith(AndroidJUnit4::class)
class BundledPolicySignatureTest {
    @Test fun actualPolicySignerMatchesBundledPublicAnchor() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val fixture = JSONObject(instrumentation.context.assets.open("pinned-ru-signed-smoke.json")
            .bufferedReader().use { it.readText() })
        val keys = JSONObject(instrumentation.targetContext.assets.open("pinned-ru-keys.json")
            .bufferedReader().use { it.readText() })
        val services = JSONObject(instrumentation.targetContext.assets.open("pinned-ru-seed.json")
            .bufferedReader().use { it.readText() }).getJSONArray("services")
        val domains = (0 until services.length()).flatMap { index ->
            val names = services.getJSONObject(index).getJSONArray("domains")
            (0 until names.length()).map { names.getString(it) }
        }.toSet()
        val verified = PinnedRuPolicy.verify(fixture.getJSONObject("envelope"), keys, domains,
            fixture.getJSONObject("outbound"), "DE", "all_public_ru_safe", BuildConfig.VERSION_CODE)
        assertEquals(1L, verified.version)
        assertEquals("all_public_ru_safe", verified.routingScope)
        assertEquals(domains, verified.mandatoryDomains)
    }
}
