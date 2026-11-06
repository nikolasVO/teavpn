package app.teavpn.android.vpn

import java.time.Instant

/** Wall time is used only once to translate the signed server deadline into monotonic time. */
internal object PhoneVpnLeaseClock {
    const val MAX_LEASE_MILLIS = 15 * 60 * 1000L

    fun deadline(expiresAt: String?, wallMillis: Long, elapsedMillis: Long): Long {
        val duration = if (expiresAt == null) MAX_LEASE_MILLIS else
            (Instant.parse(expiresAt).toEpochMilli() - wallMillis).coerceAtMost(MAX_LEASE_MILLIS)
        require(duration > 0) { "access_expired" }
        return Math.addExact(elapsedMillis, duration)
    }
}
