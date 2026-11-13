package app.teavpn.android.vpn

import android.content.Context
import android.content.ContextWrapper
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.KeyPairGenerator
import java.security.Signature
import java.util.Base64
import java.util.UUID

/** Ephemeral test trust anchor; never installs a production enrollment or key. */
@RunWith(AndroidJUnit4::class)
class PinnedRuStoreTest {
    private val key = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
    private val seed = (1..50).map { "service$it.example" }.toSet()
    private val keys = JSONObject().put("test", Base64.getEncoder().encodeToString(key.public.encoded))
    private fun source(version: Long): String {
        val uuid = "005b4b35-78db-4e0d-9e57-494275b1c328"
        val policy = JSONObject().put("schema_version", 1).put("policy_version", version)
            .put("issued_at", "2020-01-01T00:00:00Z").put("mode", "PINNED_RU_STRICT")
            .put("mandatory_domains", JSONArray(seed.toList())).put("min_safe_policy_schema", 1)
            .put("min_safe_client_version", 6).put("min_safe_router_version", "0.2.0")
            .put("capabilities", JSONArray(PinnedRuPolicy.capabilities))
        val binding = JSONObject().put("endpoint_host", "example.com").put("endpoint_port", 443)
            .put("routing_scope", "pinned_ru_split")
            .put("credential_sha256", PinnedRuPolicy.sha256(uuid.toByteArray())).put("selected_country", "DE")
        val payload = JSONObject().put("policy_b64", Base64.getEncoder().encodeToString(policy.toString().toByteArray()))
            .put("binding", binding).toString().toByteArray()
        val signature = Signature.getInstance("SHA256withRSA").apply { initSign(key.private); update(payload) }.sign()
        val envelope = JSONObject().put("key_id", "test").put("payload_b64", Base64.getEncoder().encodeToString(payload))
            .put("signature_b64", Base64.getEncoder().encodeToString(signature))
        return JSONObject().put("outbounds", JSONArray().put(JSONObject().put("protocol", "vless")
            .put("settings", JSONObject().put("vnext", JSONArray().put(JSONObject().put("address", "example.com")
                .put("port", 443).put("users", JSONArray().put(JSONObject().put("id", uuid))))))))
            .put("teavpn", JSONObject().put("pinned_ru", envelope).put("selected_country", "DE")
                .put("routing_scope", "pinned_ru_split")).toString()
    }
    private fun context(): Context {
        val base = InstrumentationRegistry.getInstrumentation().targetContext
        val directory = File(base.noBackupFilesDir, "policy-test-${UUID.randomUUID()}").apply { mkdir() }
        return object : ContextWrapper(base) { override fun getNoBackupFilesDir(): File = directory }
    }
    private fun store(context: Context) = PinnedRuStore(context, { keys }, { seed })
    @Test fun signaturesAndInitializationSurviveRecreationAndMissingAllocatorNeverResets() {
        val context = context()
        try {
            val first = store(context)
            val policy = first.verify(source(2))!!
            val allocator = first.fakeDnsDirectory()
            first.applied(policy)
            val journals = allocator.listFiles()!!.associate { it.name to it.readBytes().toList() }
            val restarted = store(context)
            assertTrue(restarted.enrolled())
            assertEquals(2L, restarted.verify(source(2))!!.version)
            assertEquals(allocator, restarted.fakeDnsDirectory())
            assertEquals(journals, allocator.listFiles()!!.associate { it.name to it.readBytes().toList() })
            val scopeTampered = JSONObject(source(2))
            scopeTampered.getJSONObject("teavpn").put("routing_scope", "all_public_ru_safe")
            assertThrows(IllegalArgumentException::class.java) { restarted.verify(scopeTampered.toString()) }
            assertThrows(IllegalArgumentException::class.java) { restarted.verify(source(1)) }
            assertThrows(IllegalArgumentException::class.java) { restarted.verify("{\"outbounds\":[]}") }
            assertTrue(allocator.deleteRecursively())
            assertThrows(IllegalArgumentException::class.java) { store(context).fakeDnsDirectory() }
            assertFalse("Missing allocator must never be recreated", allocator.exists())
        } finally { context.noBackupFilesDir.deleteRecursively() }
    }
    @Test fun invalidFirstPolicyStillPersistsMandatoryGuardWithoutCreatingAllocator() {
        val context = context()
        try {
            val invalid = JSONObject(source(1))
            invalid.getJSONObject("teavpn").getJSONObject("pinned_ru").put("signature_b64", "AAAA")
            assertThrows(IllegalArgumentException::class.java) { store(context).verify(invalid.toString()) }
            assertTrue(store(context).enrolled())
            assertThrows(IllegalArgumentException::class.java) { store(context).verify("{\"outbounds\":[]}") }
            assertFalse(File(context.noBackupFilesDir, PinnedRuFakeDnsState.DIRECTORY_NAME).exists())
        } finally { context.noBackupFilesDir.deleteRecursively() }
    }
}
