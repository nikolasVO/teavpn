package app.teavpn.android.vpn

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.security.KeyPairGenerator
import java.security.Signature
import java.time.Instant
import java.util.Base64

class PinnedRuPolicyTest {
    private val key = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
    private val seed = (1..50).map { "service$it.example" }.toSet()
    private val keys = JSONObject().put("test", Base64.getEncoder().encodeToString(key.public.encoded))
    private fun policy(version: Long = 1) = JSONObject().put("schema_version", 1).put("policy_version", version)
        .put("mode", "PINNED_RU_STRICT").put("issued_at", "2020-01-01T00:00:00Z")
        .put("mandatory_domains", JSONArray(seed.toList())).put("min_safe_policy_schema", 1)
        .put("min_safe_client_version", 6).put("min_safe_router_version", "0.1.0")
        .put("capabilities", JSONArray(PinnedRuPolicy.capabilities))
    private fun outbound() = JSONObject().put("protocol", "vless").put("settings", JSONObject().put("vnext", JSONArray().put(JSONObject()
        .put("address", "example.com").put("port", 443).put("users", JSONArray().put(JSONObject()
            .put("id", "005b4b35-78db-4e0d-9e57-494275b1c328"))))))
        .put("streamSettings", JSONObject().put("network", "tcp").put("security", "tls").put("tlsSettings", JSONObject().put("serverName", "example.com")))
    private fun envelope(policy: JSONObject = policy(), country: String = "DE", scope: String = "pinned_ru_split"): JSONObject {
        val peer = outbound().getJSONObject("settings").getJSONArray("vnext").getJSONObject(0)
        val binding = JSONObject().put("endpoint_host", "example.com").put("endpoint_port", 443).put("selected_country", country)
            .put("routing_scope", scope)
            .put("credential_sha256", PinnedRuPolicy.sha256(peer.getJSONArray("users").getJSONObject(0).getString("id").toByteArray()))
        val raw = JSONObject().put("policy_b64", Base64.getEncoder().encodeToString(policy.toString().toByteArray()))
            .put("binding", binding).toString().toByteArray()
        val signer = Signature.getInstance("SHA256withRSA"); signer.initSign(key.private); signer.update(raw)
        return JSONObject().put("key_id", "test").put("payload_b64", Base64.getEncoder().encodeToString(raw))
            .put("signature_b64", Base64.getEncoder().encodeToString(signer.sign()))
    }
    private fun verify(value: JSONObject, floor: Long = 0, digest: String? = null, country: String = "DE",
                       scope: String = "pinned_ru_split") =
        PinnedRuPolicy.verify(value, keys, seed, outbound(), country, scope, 6, floor, digest)
    private fun rejects(run: () -> Unit) {
        try { run(); fail("Unsafe policy accepted") } catch (_: IllegalArgumentException) { }
    }
    @Test fun signatureAndDurableFloorRejectRollbackAndEquivocation() {
        val value = policy(); val trusted = verify(envelope(value))
        verify(envelope(value, "NL"), trusted.version, trusted.digest, "NL")
        rejects { verify(envelope(value), 2) }
        rejects { verify(envelope(policy()), 1, "0".repeat(64)) }
        rejects { verify(envelope(value).put("signature_b64", "AAAA")) }
        rejects { verify(envelope(value).put("key_id", "unknown")) }
        rejects { verify(envelope(value), country = "NL") }
        rejects { verify(envelope(value), scope = "all_public_ru_safe") }
        assertEquals("all_public_ru_safe", verify(envelope(value, scope = "all_public_ru_safe"),
            scope = "all_public_ru_safe").routingScope)
    }
    @Test fun mandatorySeedAndClientCompatibilityCannotBeWeakened() {
        rejects { verify(envelope(policy().put("mandatory_domains", JSONArray(seed.drop(1))))) }
        rejects { verify(envelope(policy().put("min_safe_client_version", 7))) }
        rejects { verify(envelope(policy().put("min_safe_client_version", 5))) }
        rejects { verify(envelope(policy().put("capabilities", JSONArray(PinnedRuPolicy.capabilities.dropLast(1))))) }
        rejects { verify(envelope(policy().put("mode", "AUTO_RU"))) }
        rejects { verify(envelope(policy().put("issued_at", Instant.now().plusSeconds(600).toString()))) }
    }
    @Test fun realRuntimeUsesOnlyMetadataDnsAndBlocksStaleFakeAddresses() {
        val source = JSONObject().put("outbounds", JSONArray().put(outbound())).put("teavpn", JSONObject().put("pinned_ru", envelope()))
        rejects { PhoneVpnConfig.prepare(source.toString(), 42) }
        rejects { PhoneVpnConfig.prepare(source.toString(), 42, strictVerified = true) }
        val runtime = JSONObject(PhoneVpnConfig.prepare(source.toString(), 42, strictVerified = true,
            persistentFakeDnsStateDir = "/private/local-fakedns", mandatoryDomains = seed))
        assertEquals("/private/local-fakedns", runtime.getJSONObject("env").getString("TEAVPN_FAKEDNS_STATE_DIR"))
        assertEquals(seed, JSONArray(runtime.getJSONObject("env").getString("TEAVPN_FAKEDNS_MANDATORY_DOMAINS"))
            .let { array -> (0 until array.length()).map { array.getString(it) }.toSet() })
        assertEquals("0", runtime.getJSONObject("env").getString("TEAVPN_FAKEDNS_SAFE_RU_ONLY"))
        assertEquals("fakedns", runtime.getJSONObject("dns").getJSONArray("servers").getString(0))
        assertEquals("fakedns", runtime.getJSONArray("inbounds").getJSONObject(0).getJSONObject("sniffing").getJSONArray("destOverride").getString(0))
        assertEquals("block", runtime.getJSONObject("routing").getJSONArray("rules").getJSONObject(1).getString("outboundTag"))
        assertFalse(runtime.toString().contains("\"protocol\":\"freedom\""))
        val fingerprint = PhoneVpnConfig.fingerprint(source.toString())
        source.getJSONObject("teavpn").getJSONObject("pinned_ru").put("signature_b64", "AAAA")
        assertNotEquals("Changed signatures must return through policy verification",
            fingerprint, PhoneVpnConfig.fingerprint(source.toString()))
    }
}
