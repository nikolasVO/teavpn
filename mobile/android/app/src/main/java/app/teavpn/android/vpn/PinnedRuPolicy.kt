package app.teavpn.android.vpn

import org.json.JSONObject
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.Signature
import java.security.interfaces.RSAPublicKey
import java.security.spec.X509EncodedKeySpec
import java.time.Instant
import java.util.Base64

/** Exact-byte signatures; only global policy bytes participate in anti-rollback. */
internal object PinnedRuPolicy {
    private fun JSONObject.keySet(): Set<String> = keys().asSequence().toSet()
    val capabilities = listOf("pinned-ru-strict-v1", "fakedns-vless-domain-v1", "no-public-bypass-v1", PinnedRuFakeDnsState.CAPABILITY)
    data class Verified(val version: Long, val digest: String, val envelope: JSONObject,
                        val mandatoryDomains: Set<String>, val routingScope: String)
    fun sha256(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes)
        .joinToString("") { "%02x".format(it.toInt() and 255) }

    fun verify(envelope: JSONObject, keys: JSONObject, seed: Set<String>, outbound: JSONObject,
               country: String, routingScope: String, clientVersion: Int, floorVersion: Long = 0, floorDigest: String? = null,
               now: Instant = Instant.now()): Verified {
        require(seed.size == 50) { "pinned_seed_invalid" }
        require(envelope.keySet() == setOf("key_id", "payload_b64", "signature_b64")) { "pinned_envelope_invalid" }
        val keyId = envelope.getString("key_id")
        require(keyId.matches(Regex("[A-Za-z0-9_-]{1,64}")) && keys.has(keyId)) { "pinned_key_unknown" }
        fun decode(value: String): ByteArray {
            require(value.length <= 524288) { "pinned_policy_size" }
            return Base64.getDecoder().decode(value).also {
                require(Base64.getEncoder().encodeToString(it) == value) { "pinned_policy_encoding" }
            }
        }
        val raw = decode(envelope.getString("payload_b64"))
        val key = KeyFactory.getInstance("RSA").generatePublic(X509EncodedKeySpec(decode(keys.getString(keyId)))) as RSAPublicKey
        require(key.modulus.bitLength() in 2048..8192) { "pinned_key_strength" }
        val verifier = Signature.getInstance("SHA256withRSA")
        verifier.initVerify(key); verifier.update(raw)
        val signatureValid = try { verifier.verify(decode(envelope.getString("signature_b64"))) }
            catch (_: java.security.SignatureException) { false }
        require(signatureValid) { "pinned_signature_invalid" }
        val signed = JSONObject(String(raw, Charsets.UTF_8))
        require(signed.keySet() == setOf("policy_b64", "binding")) { "pinned_payload_invalid" }
        val policyBytes = decode(signed.getString("policy_b64"))
        val policy = JSONObject(String(policyBytes, Charsets.UTF_8))
        require(policy.keySet() == setOf("schema_version", "policy_version", "issued_at", "mode", "mandatory_domains",
            "min_safe_policy_schema", "min_safe_client_version", "min_safe_router_version", "capabilities")) { "pinned_schema_invalid" }
        require(policy.getInt("schema_version") == 1 && policy.getInt("min_safe_policy_schema") == 1 &&
            policy.getString("mode") == "PINNED_RU_STRICT") { "pinned_schema_unsupported" }
        require(policy.getInt("min_safe_client_version") in 6..clientVersion) { "pinned_upgrade_required" }
        require(!Instant.parse(policy.getString("issued_at")).isAfter(now.plusSeconds(300))) { "pinned_policy_time" }
        val names = policy.getJSONArray("mandatory_domains")
        require(names.length() in 50..2000) { "pinned_seed_removed" }
        val domains = (0 until names.length()).map { names.getString(it) }
        require(domains.toSet().containsAll(seed) && domains.toSet().size == domains.size &&
            domains.all { it.matches(Regex("(?:[a-z0-9-]+\\.)+[a-z0-9-]+")) }) { "pinned_seed_removed" }
        val caps = policy.getJSONArray("capabilities")
        require((0 until caps.length()).map { caps.getString(it) }.toSet() == capabilities.toSet()) { "pinned_capabilities_unsupported" }
        val peer = outbound.getJSONObject("settings").getJSONArray("vnext").getJSONObject(0)
        val binding = signed.getJSONObject("binding")
        require(binding.keySet() == setOf("endpoint_host", "endpoint_port", "credential_sha256", "selected_country", "routing_scope")) { "pinned_binding_invalid" }
        require(routingScope in setOf("all_public_ru_safe", "pinned_ru_split") &&
            binding.getString("routing_scope") == routingScope) { "pinned_scope_mismatch" }
        require(binding.getString("endpoint_host") == peer.getString("address") &&
            binding.getInt("endpoint_port") == peer.getInt("port") && binding.getString("selected_country") == country &&
            binding.getString("credential_sha256") == sha256(peer.getJSONArray("users").getJSONObject(0).getString("id").toByteArray(Charsets.UTF_8))) { "pinned_transport_mismatch" }
        val version = policy.getLong("policy_version")
        val digest = sha256(policyBytes)
        require(version in 1 until 9007199254740992L && version >= floorVersion &&
            (version != floorVersion || floorDigest == digest)) { "pinned_policy_rollback" }
        return Verified(version, digest, envelope, domains.toSet(), routingScope)
    }
}
