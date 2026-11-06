package app.teavpn.android.vpn

import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class PhoneVpnLeaseClockTest {
    private val wall = Instant.parse("2026-11-06T12:00:00Z").toEpochMilli()
    @Test fun mapsServerDeadlineToMonotonicClock() {
        assertEquals(305_000, PhoneVpnLeaseClock.deadline("2026-11-06T12:05:00Z", wall, 5_000))
    }
    @Test fun clampsOversizedServerLease() {
        assertEquals(905_000, PhoneVpnLeaseClock.deadline("2027-11-06T12:05:00Z", wall, 5_000))
    }
    @Test fun fallbackForOwnerNativeSmokeIsStillBounded() {
        assertEquals(905_000, PhoneVpnLeaseClock.deadline(null, wall, 5_000))
    }
    @Test fun rejectsExpiredOrMalformedDeadline() {
        for (expiry in listOf("2026-11-06T12:00:00Z", "2025-11-06T12:05:00Z", "not-a-date")) {
            try { PhoneVpnLeaseClock.deadline(expiry, wall, 5_000); fail("expired access accepted") }
            catch (_: Exception) { }
        }
    }
}
