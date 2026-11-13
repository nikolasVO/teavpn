package app.teavpn.android.vpn

import app.teavpn.android.data.HttpNativeAccountApi
import org.junit.Assert.*
import org.junit.Test

class PhoneVpnStateTest {
    private val connected = PhoneVpnState(PhoneVpnStatus.CONNECTED, startedAtMillis = 500,
        strictMode = true, systemLockdown = true, appliedPolicyVersion = 7,
        receivedPolicyVersion = 7, oldConnectionsResetAtMillis = 125_000,
        policyApplicationStatus = "applied")

    @Test fun failedWorkerKeepsPolicyHistoryAndReportsItAsUnavailable() {
        listOf("core_stopped", "tunnel_unreachable", "access_expired", "access_revoked", "service_start_failed").forEach { code ->
            val failed = connected.withFailure(code)
            assertEquals(PhoneVpnStatus.ERROR, failed.status)
            assertEquals(code, failed.errorCode)
            assertNull(failed.startedAtMillis)
            assertTrue(failed.strictMode)
            assertTrue(failed.systemLockdown)
            assertEquals(7L, failed.appliedPolicyVersion)
            assertEquals(125_000L, failed.oldConnectionsResetAtMillis)
            val report = HttpNativeAccountApi.heartbeatBody(false, failed)
            assertFalse(report.getBoolean("vpn_connected"))
            val policy = report.getJSONObject("policy_application")
            assertEquals(7L, policy.getLong("received_policy_version"))
            assertEquals(7L, policy.getLong("applied_policy_version"))
            assertEquals(125.0, policy.getDouble("old_connections_reset_at"), 0.0)
            assertEquals("verified_not_applied", policy.getString("policy_application_status"))
        }
    }

    @Test fun lostLockdownIsReportedWithoutDiscardingVerifiedPolicy() {
        val failed = connected.withFailure("pinned_lockdown_required", lockdown = false)
        assertFalse(failed.systemLockdown)
        assertEquals(7L, failed.receivedPolicyVersion)
        assertEquals("protection_required", failed.policyApplicationStatus)
    }

    @Test fun rejectedRotationKeepsLastAppliedVersionAndNewVerifiedVersion() {
        val failed = connected.withFailure("pinned_policy_rejected", receivedVersion = 8)
        assertEquals(7L, failed.appliedPolicyVersion)
        assertEquals(8L, failed.receivedPolicyVersion)
        assertEquals("rejected", failed.policyApplicationStatus)
    }

    @Test fun legacyFailureDoesNotInventStrictEnrollmentOrPolicy() {
        val failed = PhoneVpnState(PhoneVpnStatus.CONNECTED).withFailure("core_stopped")
        assertFalse(failed.strictMode)
        assertNull(failed.policyApplicationStatus)
        assertFalse(HttpNativeAccountApi.heartbeatBody(false, failed).has("policy_application"))
    }
}
