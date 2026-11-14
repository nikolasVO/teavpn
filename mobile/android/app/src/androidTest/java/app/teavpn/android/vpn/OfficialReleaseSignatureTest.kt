package app.teavpn.android.vpn

import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.os.Build
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.security.MessageDigest

/** Opt-in verification of the installed, minified production package. */
@RunWith(AndroidJUnit4::class)
class OfficialReleaseSignatureTest {
    @Test fun installedOfficialPackageHasPinnedReleaseCertificate() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val arguments = InstrumentationRegistry.getArguments()
        assumeTrue(arguments.getString("officialReleaseE2e") == "true")
        val context = instrumentation.targetContext
        assertEquals("app.teavpn.android", context.packageName)
        assertEquals(0, context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE)
        val expected = requireNotNull(arguments.getString("officialCertificateSha256"))
        assertTrue(expected.matches(Regex("[0-9a-f]{64}")))
        @Suppress("DEPRECATION")
        val certificates = if (Build.VERSION.SDK_INT >= 28) {
            context.packageManager.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
                .signingInfo!!.apkContentsSigners
        } else {
            context.packageManager.getPackageInfo(context.packageName, PackageManager.GET_SIGNATURES).signatures!!
        }
        assertEquals(1, certificates.size)
        val actual = MessageDigest.getInstance("SHA-256").digest(certificates.single().toByteArray())
            .joinToString("") { "%02x".format(it) }
        assertEquals(expected, actual)
    }
}
